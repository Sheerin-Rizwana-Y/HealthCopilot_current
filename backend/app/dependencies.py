from __future__ import annotations

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .auth import decode_token_claims
from .database import db

bearer = HTTPBearer(auto_error=False)


def get_current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    claims = decode_token_claims(credentials.credentials)
    if not claims:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired access token")
    user = db.users.find_one({"username": claims["sub"], "is_active": True})
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account is inactive or missing")
    if claims.get("ver", 0) != user.get("token_version", 0):
        raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")
    return user


def require_patient_access(patient_id: str, user: dict) -> None:
    if user.get("role") == "technician":
        raise HTTPException(status_code=403, detail="Technicians cannot access patient medical records")
    if user.get("role") == "admin":
        return
    if patient_id not in user.get("patient_ids", []):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This account is not assigned to that patient")
