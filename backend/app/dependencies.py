from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from datetime import datetime, timezone
import logging
from .permissions import ROLES, CARE, can, ENDPOINT_PERMISSIONS, PUBLIC_ENDPOINTS
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .auth import decode_token_claims
from .database import db

bearer = HTTPBearer(auto_error=False)


def get_current_user(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict | None:
    if request.scope["route"].name in PUBLIC_ENDPOINTS:
        return None
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    claims = decode_token_claims(credentials.credentials)
    if not claims:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired access token")
    user = db.users.find_one({"username": claims["sub"], "is_active": True})
    if not user or user.get("role") not in ROLES or user.get("approval_status", "active") != "active":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account is inactive or missing")
    if claims.get("ver", 0) != user.get("token_version", 0):
        raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")
    return user


def security_event(user, action, outcome="denied"):
    # No URLs, request bodies, patient IDs, tokens or report contents.
    try:
        db.admin_audit_logs.insert_one({"actor": user.get("username"), "action": action,
            "outcome": outcome, "created_at": datetime.now(timezone.utc)})
    except Exception:
        logging.getLogger(__name__).warning("Security audit persistence unavailable")


def require_permission(user, permission):
    if not can(user.get("role"), permission):
        security_event(user, permission)
        raise HTTPException(403, "Access denied")


def patient_query(user):
    if user.get("role") not in CARE:
        return {"patient_id": {"$in": []}}
    query = {"patient_id": {"$in": user.get("patient_ids") or []}}
    if user.get("role") == "patient":
        query["owner_username"] = user["username"]
    return query


def require_patient_access(patient_id: str, user: dict) -> None:
    require_permission(user, "medical.read")
    query = patient_query(user)
    query["$and"] = [{"patient_id": patient_id}]
    if not db.patients.find_one(query, {"_id": 1}):
        security_event(user, "patient.access")
        raise HTTPException(403, "Access denied")


def authorize_request(request: Request, user=Depends(get_current_user)):
    name = request.scope["route"].name
    if name in PUBLIC_ENDPOINTS:
        return
    request.state.audit_user = user
    require_permission(user, ENDPOINT_PERMISSIONS.get(name, "unregistered.endpoint"))
    patient_id = request.path_params.get("patient_id")
    if patient_id:
        require_patient_access(patient_id, user)
