from __future__ import annotations

import asyncio
import logging
import secrets
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import pymupdf
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.concurrency import run_in_threadpool
from pymongo import DESCENDING
from pymongo.errors import DuplicateKeyError

from .auth import create_access_token, hash_password, verify_password
from .config import settings
from .database import close_database, db, init_database
from .dependencies import get_current_user, require_patient_access, authorize_request, require_permission, patient_query, security_event
from .schemas import (
    AdminInviteRequest,
    AdminUserUpdateRequest,
    ChangePasswordRequest,
    DeviceIngestRequest,
    EmergencyContactsUpdate,
    EmergencyResolveRequest,
    ExplainRequest,
    HistoryCreate,
    InvitationAcceptRequest,
    PatientRegisterRequest,
    LoginRequest,
    MedicationCreate,
    MedicationEventCreate,
    PatientCreate,
    PersonResponseRequest,
    SymptomCreate,
    VitalCreate,
)
from .health_alert_api import router as health_alert_router
from .profiles import router as profile_router
from .symptom_episodes import router as symptom_episode_router
from .pain_summaries import router as pain_summary_router
from .diagnosis_review import router as diagnosis_review_router
from .medications import router as medication_router, public as public_medication
from .monitoring_configurations import router as monitoring_configuration_router
from .periodic_measurements import router as periodic_measurement_router
from .permissions import ROLES, ENDPOINT_PERMISSIONS
from .serialization import serialize_document
from .services.alerts import build_rule_alerts
from .services.account_invitations import create_invitation, rotate_invitation, token_digest
from .services.contact_crypto import decrypt_phone, decrypt_value, encrypt_phone, encrypt_value
from .services.emergency import acknowledge_event, emergency_monitor_loop, emergency_status, on_reading, resolve_event
from .services.ml_service import model_status
from .services.rag_service import answer_question, rag_status, ReportRetrievalUnavailable
from .report_retrieval_api import router as retrieval_router, retrieve_authorized, recheck_sources as recheck_retrieval_sources
from .services.reports import public_report, store_report, retry_report, report_path
from .services.seed import seed_demo_data

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_database()
    seed_demo_data()
    monitor_task = asyncio.create_task(emergency_monitor_loop(), name="lifora-emergency-monitor")
    try:
        yield
    finally:
        monitor_task.cancel()
        try:
            await monitor_task
        except asyncio.CancelledError:
            pass
        close_database()


app = FastAPI(
    dependencies=[Depends(authorize_request)],
    title=settings.app_name,
    version="1.0.0",
    description=(
        "Lifora final-year project prototype: caregiver dashboard, MongoDB-backed records, "
        "local patient-report retrieval, separate trusted-reference retrieval, and optional Groq explanations. "
        "Not a medical device or diagnostic system."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Device-Token", "Idempotency-Key"],
)


from .ai_api import router as ai_router
app.include_router(ai_router)
app.include_router(profile_router)
app.include_router(retrieval_router)
app.include_router(health_alert_router)
app.include_router(symptom_episode_router)
app.include_router(pain_summary_router)
app.include_router(monitoring_configuration_router)
app.include_router(periodic_measurement_router)
app.include_router(diagnosis_review_router)
app.include_router(medication_router)

def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def public_user(user: dict) -> dict:
    return {
        "username": user.get("username"),
        "email": user.get("email", user.get("username")),
        "full_name": user.get("full_name", ""),
        "role": user.get("role"),
        "patient_ids": [] if user.get("role") == "technician" else user.get("patient_ids", []),
        "is_active": bool(user.get("is_active", False)),
        "approval_status": user.get("approval_status", "active" if user.get("is_active") else "deactivated"),
        "created_at": user.get("created_at"),
    }


def audit_admin_action(admin: dict, action: str, target: str, details: dict | None = None) -> None:
    db.admin_audit_logs.insert_one({
        "actor": admin.get("username"),
        "action": action,
        "target": target,
        "details": details or {},
        "created_at": now_utc(),
        "outcome": "allowed",
    })


def get_patient_or_404(patient_id: str, user: dict) -> dict:
    require_patient_access(patient_id, user)
    patient = db.patients.find_one({"patient_id": patient_id})
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    return patient


def store_vital(patient_id: str, reading: dict, source_override: str | None = None) -> dict:
    record = dict(reading)
    record["patient_id"] = patient_id
    record["recorded_at"] = record.get("recorded_at") or now_utc()
    if source_override:
        record["source"] = source_override
    record.setdefault("source", "caregiver_manual")
    record.setdefault("fall_detected", False)
    patient_record = db.patients.find_one({"patient_id": patient_id}, {"synthetic": 1}) or {}
    record["synthetic"] = bool(patient_record.get("synthetic")) or record.get("source") in {"simulator", "synthetic_demo_seed"}
    inserted = db.vitals.insert_one(record)
    record["id"] = str(inserted.inserted_id)

    alerts = build_rule_alerts(patient_id, record)
    if alerts:
        db.alerts.insert_many(alerts)

    try:
        # Additive emergency layer consumes the existing fall flag and available sensor data.
        # The ML model itself is not loaded, retrained, or modified here.
        on_reading(patient_id, record)
        emergency_processing_status = "processed"
    except Exception as exc:
        # Keep the raw reading stored, but persist a sanitized failure marker so it is not silent.
        emergency_processing_status = "failed"
        logger.error("Emergency event processing failed (%s)", type(exc).__name__)
    record["emergency_processing_status"] = emergency_processing_status
    db.vitals.update_one({"_id": inserted.inserted_id}, {"$set": {"emergency_processing_status": emergency_processing_status}})

    if record.get("medicine_box_open") is True:
        db.medication_events.insert_one({
            "patient_id": patient_id,
            "event": "box_opened",
            "notes": "Recorded by a device reading; does not prove a dose was taken.",
            "recorded_at": record["recorded_at"],
            "source": record.get("source", "unknown"),
        })
    return record


@app.get("/api/v1/health")
def health_check():
    return {"status": "ok", "service": "lifora-api", "timestamp": now_utc().isoformat()}


@app.post("/api/v1/auth/login")
def login(payload: LoginRequest):
    login_name = payload.username.strip().lower()
    user = db.users.find_one({
        "$or": [{"username": login_name}, {"email": login_name}],
        "is_active": True,
    })
    if not user or user.get("role") not in ROLES or user.get("approval_status", "active") != "active" or not verify_password(payload.password, user.get("password_hash", "")):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email/username or password")
    token = create_access_token(user["username"], user.get("token_version", 0))
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": public_user(user),
    }


@app.get("/api/v1/auth/me")
def who_am_i(user: dict = Depends(get_current_user)):
    return public_user(user)


@app.post("/api/v1/auth/register", status_code=201)
def register_patient(payload: PatientRegisterRequest):
    """Create an active Patient account and issue separate invitations to linked contacts."""
    email = payload.email
    if db.users.find_one({"$or": [{"username": email}, {"email": email}]}):
        raise HTTPException(status_code=409, detail="An account already exists for this email address")

    try:
        patient_phone_encrypted = encrypt_phone(payload.phone) if payload.phone else None
        encrypted_contact_phones = {
            contact.email: encrypt_phone(contact.phone) if contact.phone else None
            for contact in payload.linked_contacts
        }
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    now = now_utc()
    patient_id = f"PAT-{uuid.uuid4().hex[:12].upper()}"
    patient_record = {
        "patient_id": patient_id,
        "display_name": payload.full_name,
        "email": email,
        "phone_encrypted": patient_phone_encrypted,
        "synthetic": False,
        "created_at": now,
        "status": "active",
        "registration_source": "self_registration",
        "owner_username": email,
    }
    user_record = {
        "username": email,
        "email": email,
        "full_name": payload.full_name,
        "password_hash": hash_password(payload.password),
        "phone_encrypted": patient_phone_encrypted,
        "role": "patient",
        "patient_ids": [patient_id],
        "is_active": True,
        "approval_status": "active",
        "created_at": now,
        "updated_at": now,
    }

    try:
        db.patients.insert_one(patient_record)
        db.users.insert_one(user_record)
    except DuplicateKeyError as exc:
        db.patients.delete_one({"patient_id": patient_id})
        raise HTTPException(status_code=409, detail="An account or patient profile already exists") from exc
    except Exception:
        db.patients.delete_one({"patient_id": patient_id})
        raise

    contact_results = []
    for contact in payload.linked_contacts:
        existing_user = db.users.find_one({"$or": [{"username": contact.email}, {"email": contact.email}]})
        contact_record = {
            "contact_id": uuid.uuid4().hex,
            "patient_id": patient_id,
            "role": contact.role,
            "full_name": contact.full_name,
            "email": contact.email,
            "phone_encrypted": encrypted_contact_phones.get(contact.email),
            "relationship": contact.relationship,
            "created_at": now,
            "created_by": email,
            "link_status": "existing_account_requires_admin_assignment" if existing_user else "invitation_pending",
        }
        if existing_user:
            db.patient_contacts.insert_one(contact_record)
            contact_results.append({
                "role": contact.role,
                "email": contact.email,
                "status": "existing_account_requires_admin_assignment",
                "message": "This email already has a Lifora account. An Admin must assign patient access.",
            })
            continue

        try:
            invitation = create_invitation(
                email=contact.email,
                full_name=contact.full_name,
                role=contact.role,
                patient_ids=[patient_id],
                invited_by=email,
            )
            contact_record["invitation_id"] = invitation["invitation_id"]
            db.patient_contacts.insert_one(contact_record)
            result = {
                "role": contact.role,
                "email": contact.email,
                "status": "invitation_sent" if invitation["email_sent"] else "invitation_link_ready",
                "email_sent": invitation["email_sent"],
                "expires_at": invitation["expires_at"],
            }
            if not invitation["email_sent"]:
                result["invitation_url"] = invitation["invitation_url"]
            contact_results.append(result)
        except Exception as exc:
            logger.error("Linked contact invitation creation failed")
            contact_results.append({
                "role": contact.role,
                "email": contact.email,
                "status": "invitation_failed",
                "message": f"The patient account was created, but this contact invitation needs Admin follow-up ({type(exc).__name__}).",
            })

    return {
        "message": "Patient account created and activated. Linked contacts must accept their own invitations and set their own passwords.",
        "patient_id": patient_id,
        "email": email,
        "contact_invitations": contact_results,
    }


@app.post("/api/v1/auth/invitations/accept")
def accept_invitation(payload: InvitationAcceptRequest):
    token_hash = token_digest(payload.token)
    invitation = db.invitations.find_one({
        "token_hash": token_hash,
        "status": "pending",
        "expires_at": {"$gt": now_utc()},
    })
    if not invitation:
        raise HTTPException(status_code=400, detail="Invitation link is invalid, expired, or already used")

    email = invitation["email"].strip().lower()
    if db.users.find_one({"$or": [{"username": email}, {"email": email}]}):
        raise HTTPException(status_code=409, detail="An account already exists for this email. Ask an Admin to link the existing account.")
    if invitation.get("role") not in {"caregiver", "family_member", "doctor", "technician", "admin"}:
        raise HTTPException(400, "Invitation is unavailable")
    if invitation.get("role") in {"admin", "technician"}:
        issuer = db.users.find_one({"username": invitation.get("invited_by"), "role": "admin", "is_active": True})
        if not issuer or issuer.get("approval_status", "active") != "active" or invitation.get("patient_ids"):
            raise HTTPException(400, "Invitation is unavailable")
    patient_ids = invitation.get("patient_ids", [])
    if patient_ids:
        existing_patient_ids = {row["patient_id"] for row in db.patients.find({"patient_id": {"$in": patient_ids}}, {"patient_id": 1})}
        if set(patient_ids) - existing_patient_ids:
            raise HTTPException(status_code=409, detail="Invitation contains unavailable patient associations. Ask an Admin for a new invitation.")

    try:
        encrypted_phone = encrypt_phone(payload.phone)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Contact encryption is unavailable") from exc
    now = now_utc()
    user_record = {
        "username": email,
        "email": email,
        "full_name": invitation.get("full_name", ""),
        "password_hash": hash_password(payload.password),
        "phone_encrypted": encrypted_phone,
        "role": invitation["role"],
        "patient_ids": patient_ids,
        "is_active": True,
        "approval_status": "active",
        "created_at": now,
        "updated_at": now,
        "invited_by": invitation.get("invited_by"),
    }
    try:
        db.users.insert_one(user_record)
    except DuplicateKeyError as exc:
        raise HTTPException(status_code=409, detail="An account already exists for this email") from exc

    db.invitations.update_one(
        {"invitation_id": invitation["invitation_id"], "status": "pending"},
        {"$set": {"status": "accepted", "accepted_at": now, "accepted_by": email}, "$unset": {"token_hash": ""}},
    )
    db.patient_contacts.update_many(
        {"invitation_id": invitation["invitation_id"]},
        {"$set": {"link_status": "accepted", "accepted_at": now}},
    )
    token = create_access_token(email)
    return {"access_token": token, "token_type": "bearer", "user": public_user(user_record)}


@app.post("/api/v1/auth/change-password")
def change_own_password(payload: ChangePasswordRequest, user: dict = Depends(get_current_user)):
    if not verify_password(payload.current_password, user.get("password_hash", "")):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    result = db.users.update_one(
        {"username": user["username"], "password_hash": user["password_hash"], "is_active": True},
        {"$set": {"password_hash": hash_password(payload.new_password), "password_changed_at": now_utc(), "updated_at": now_utc()}, "$inc": {"token_version": 1}},
    )
    if not result.modified_count:
        raise HTTPException(status_code=409, detail="Account changed. Please sign in again.")
    audit_admin_action(user, "change_own_password", user["username"])
    return {"status": "updated", "reauthenticate": True, "message": "Password changed. Sign in again on all devices."}


@app.get("/api/v1/admin/users")
def admin_list_users(user: dict = Depends(get_current_user)):
    require_permission(user, "admin")
    rows = db.users.find({}, {"password_hash": 0}).sort("created_at", DESCENDING)
    return [public_user(row) for row in rows]


@app.get("/api/v1/admin/invitations")
def admin_list_invitations(user: dict = Depends(get_current_user)):
    require_permission(user, "admin")
    rows = db.invitations.find({}, {"token_hash": 0}).sort("created_at", DESCENDING).limit(200)
    return [serialize_document(row) for row in rows]


@app.get("/api/v1/admin/patient-contacts")
def admin_list_patient_contact_requests(user: dict = Depends(get_current_user)):
    require_permission(user, "admin")
    rows = db.patient_contacts.find({"link_status": "existing_account_requires_admin_assignment"}).sort("created_at", DESCENDING)
    return [serialize_document(row) for row in rows]


@app.post("/api/v1/admin/patient-contacts/{contact_id}/assign")
def admin_assign_existing_contact(contact_id: str, user: dict = Depends(get_current_user)):
    require_permission(user, "admin")
    contact = db.patient_contacts.find_one({"contact_id": contact_id, "link_status": "existing_account_requires_admin_assignment"})
    if not contact:
        raise HTTPException(status_code=404, detail="Pending existing-account contact request not found")
    target = db.users.find_one({"$or": [{"username": contact["email"]}, {"email": contact["email"]}], "is_active": True})
    if not target:
        raise HTTPException(status_code=404, detail="The linked email does not have an active Lifora account")
    if contact.get("role") not in {"caregiver", "family_member", "doctor"}:
        raise HTTPException(403, "Access denied")
    if target.get("role") != contact.get("role"):
        raise HTTPException(status_code=409, detail=f"The existing account role is {target.get('role')}; change the role to {contact.get('role')} before assigning it")
    if not db.patients.find_one({"patient_id": contact["patient_id"]}, {"_id": 1}):
        raise HTTPException(status_code=409, detail="Patient association is no longer available")
    db.users.update_one({"username": target["username"]}, {"$addToSet": {"patient_ids": contact["patient_id"]}, "$set": {"updated_at": now_utc()}})
    db.patient_contacts.update_one(
        {"contact_id": contact_id},
        {"$set": {"link_status": "linked", "linked_at": now_utc(), "linked_by": user["username"]}},
    )
    audit_admin_action(user, "assign_existing_contact", contact["email"], {"association_changed": True, "role": contact["role"]})
    return {"status": "linked", "email": contact["email"], "patient_id": contact["patient_id"]}


@app.post("/api/v1/admin/users/invite", status_code=201)
def admin_invite_user(payload: AdminInviteRequest, user: dict = Depends(get_current_user)):
    require_permission(user, "admin")
    if db.users.find_one({"$or": [{"username": payload.email}, {"email": payload.email}]}):
        raise HTTPException(status_code=409, detail="An account already exists for this email")
    if payload.patient_ids:
        found = {row["patient_id"] for row in db.patients.find({"patient_id": {"$in": payload.patient_ids}}, {"patient_id": 1})}
        missing = sorted(set(payload.patient_ids) - found)
        if missing:
            raise HTTPException(status_code=422, detail=f"Unknown patient ID(s): {', '.join(missing)}")
    invitation = create_invitation(
        email=payload.email,
        full_name=payload.full_name,
        role=payload.role,
        patient_ids=payload.patient_ids,
        invited_by=user["username"],
    )
    audit_admin_action(user, "invite_user", payload.email, {"role": payload.role, "association_count": len(payload.patient_ids)})
    return {**invitation, "email": payload.email, "role": payload.role, "message": "Invitation created. The recipient sets their own password."}


@app.post("/api/v1/admin/invitations/{invitation_id}/link")
def admin_rotate_invitation_link(invitation_id: str, user: dict = Depends(get_current_user)):
    require_permission(user, "admin")
    invitation = db.invitations.find_one({"invitation_id": invitation_id, "status": "pending"})
    if not invitation:
        raise HTTPException(status_code=404, detail="Pending invitation not found")
    result = rotate_invitation(invitation)
    audit_admin_action(user, "rotate_invitation_link", invitation.get("email", ""), {"invitation_id": invitation_id})
    return result


@app.patch("/api/v1/admin/users/{username}")
def admin_update_user(username: str, payload: AdminUserUpdateRequest, user: dict = Depends(get_current_user)):
    require_permission(user, "admin")
    target = db.users.find_one({"username": username}, {"password_hash": 0})
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    changes = {key: value for key, value in payload.model_dump(exclude_unset=True).items() if value is not None}
    if not changes:
        raise HTTPException(status_code=422, detail="Provide at least one account field to update")
    if "patient_ids" in changes:
        found = {row["patient_id"] for row in db.patients.find({"patient_id": {"$in": changes["patient_ids"]}}, {"patient_id": 1})}
        missing = sorted(set(changes["patient_ids"]) - found)
        if missing:
            raise HTTPException(status_code=422, detail=f"Unknown patient ID(s): {', '.join(missing)}")
    resulting_role = changes.get("role", target.get("role"))
    if resulting_role != target.get("role") and "patient" in {resulting_role, target.get("role")}:
        raise HTTPException(409, "Patient ownership cannot be changed through account role edits")
    if resulting_role == "patient" and "patient_ids" in changes:
        owned = {row["patient_id"] for row in db.patients.find({"owner_username": username}, {"patient_id": 1})}
        if set(changes["patient_ids"]) - owned:
            raise HTTPException(409, "Patient accounts can only be associated with their own records")
    # Concurrent administrators cannot disable one another and leave zero administrators.
    # Privileged account removal needs a separately reviewed maintenance procedure.
    if target.get("role") == "admin" and (resulting_role != "admin" or changes.get("is_active") is False):
        raise HTTPException(409, "Administrator deactivation or demotion requires reviewed maintenance")
    changes["updated_at"] = now_utc()
    if "is_active" in changes:
        changes["approval_status"] = "active" if changes["is_active"] else "deactivated"
    resulting_patients = changes.get("patient_ids", target.get("patient_ids", []))
    if changes.get("role", target.get("role")) == "technician" and resulting_patients:
        if target.get("role") != "technician" or set(resulting_patients) - set(target.get("patient_ids", [])):
            raise HTTPException(status_code=422, detail="Technicians cannot receive patient assignments")
    update = {"$set": changes}
    if any(changes.get(key, target.get(key)) != target.get(key) for key in ("role", "is_active", "patient_ids")):
        update["$inc"] = {"token_version": 1}
    expected = {"username": username, "role": target.get("role"), "is_active": target.get("is_active"),
        "token_version": target["token_version"] if "token_version" in target else {"$exists": False}}
    result = db.users.update_one(expected, update)
    if not result.matched_count:
        raise HTTPException(409, "Account changed. Refresh before updating.")
    audit_admin_action(user, "update_user", username, {"fields": sorted(key for key in changes if key != "updated_at")})
    updated = db.users.find_one({"username": username}, {"password_hash": 0})
    return public_user(updated)


@app.get("/api/v1/patients")
def list_patients(user: dict = Depends(get_current_user)):
    query = {} if user.get("role") == "admin" else patient_query(user)
    # Admin directory is for association management, never whole medical documents.
    projection = {"patient_id": 1, "display_name": 1, "synthetic": 1, "status": 1, "created_at": 1, "_id": 0}
    return [serialize_document(x) for x in db.patients.find(query, projection).sort("created_at", DESCENDING)]


@app.post("/api/v1/patients", status_code=201)
def create_patient(payload: PatientCreate, user: dict = Depends(get_current_user)):
    require_permission(user, "admin")
    record = {
        "patient_id": payload.patient_id,
        "display_name": payload.display_name,
        "synthetic": payload.synthetic,
        "created_at": now_utc(),
        "status": "active",
    }
    try:
        db.patients.insert_one(record)
    except DuplicateKeyError as exc:
        raise HTTPException(status_code=409, detail="Patient ID already exists") from exc
    return serialize_document(record)


@app.get("/api/v1/patients/{patient_id}")
def get_patient(patient_id: str, user: dict = Depends(get_current_user)):
    patient = get_patient_or_404(patient_id, user)
    return serialize_document(patient)


@app.get("/api/v1/patients/{patient_id}/dashboard")
def dashboard_summary(patient_id: str, user: dict = Depends(get_current_user)):
    get_patient_or_404(patient_id, user)
    latest = db.vitals.find_one({"patient_id": patient_id}, sort=[("recorded_at", DESCENDING)])
    recent_alerts = list(db.alerts.find({"patient_id": patient_id, "acknowledged": False}).sort("created_at", DESCENDING).limit(8))
    recent_symptoms = list(db.symptoms.find({"patient_id": patient_id}).sort("onset_at", DESCENDING).limit(5))
    return {
        "patient_id": patient_id,
        "latest_vitals": serialize_document(latest),
        "unacknowledged_alert_count": db.alerts.count_documents({"patient_id": patient_id, "acknowledged": False}),
        "symptom_count": db.symptoms.count_documents({"patient_id": patient_id}),
        "report_count": db.reports.count_documents({"patient_id": patient_id}),
        "history_count": db.history.count_documents({"patient_id": patient_id}),
        "recent_alerts": [serialize_document(x) for x in recent_alerts],
        "recent_symptoms": [serialize_document(x) for x in recent_symptoms],
    }


@app.get("/api/v1/patients/{patient_id}/vitals")
def list_vitals(patient_id: str, limit: int = Query(default=50, ge=1, le=250), user: dict = Depends(get_current_user)):
    get_patient_or_404(patient_id, user)
    return [serialize_document(x) for x in db.vitals.find({"patient_id": patient_id}).sort("recorded_at", DESCENDING).limit(limit)]


@app.post("/api/v1/patients/{patient_id}/vitals", status_code=201)
def create_vital(patient_id: str, payload: VitalCreate, user: dict = Depends(get_current_user)):
    require_permission(user, "vitals.write")
    get_patient_or_404(patient_id, user)
    return serialize_document(store_vital(patient_id, payload.model_dump(), source_override="caregiver_manual"))


@app.post("/api/v1/devices/ingest", status_code=201)
def ingest_device_reading(
    payload: DeviceIngestRequest,
    x_device_token: str | None = Header(default=None, alias="X-Device-Token"),
):
    expected = settings.device_ingest_token
    if not expected or not x_device_token or not secrets.compare_digest(x_device_token, expected):
        raise HTTPException(status_code=401, detail="Invalid device token")
    if not db.patients.find_one({"patient_id": payload.patient_id}):
        raise HTTPException(status_code=404, detail="Device patient is not registered")
    person_response_recorded = False
    if payload.person_response:
        checkin = db.emergency_events.find_one({
            "patient_id": payload.patient_id,
            "status": "active",
            "event_type": {"$in": ["inactivity_checkin", "inactivity_no_response", "persistent_vital_abnormality", "sensor_data_missing"]},
        }, sort=[("created_at", DESCENDING)])
        if checkin:
            acknowledge_event(payload.patient_id, checkin["event_id"], "esp32_person_button", person_response=True)
            person_response_recorded = True
        elif all(value is None for value in (payload.heart_rate_bpm, payload.spo2_percent, payload.temperature_c)) and not payload.fall_detected and payload.medicine_box_open is None and not payload.motion_event and payload.movement_detected is None and payload.movement_level is None:
            raise HTTPException(status_code=409, detail="No active inactivity check-in is waiting for a person response.")

    reading = payload.model_dump(exclude={"patient_id", "device_id", "person_response"})
    has_sensor_data = (
        any(reading.get(key) is not None for key in ("heart_rate_bpm", "spo2_percent", "temperature_c", "medicine_box_open", "motion_event", "movement_detected", "movement_level"))
        or reading.get("fall_detected") is True
    )
    if not has_sensor_data:
        return {"person_response": "recorded", "message": "Person check-in recorded; the emergency event remains unresolved until reviewed."}
    reading["device_id"] = payload.device_id
    reading["source"] = "esp32"
    result = store_vital(payload.patient_id, reading, source_override="esp32")
    response_status = "recorded" if person_response_recorded else ("no_active_checkin" if payload.person_response else None)
    return {"reading": serialize_document(result), "person_response": response_status, "message": "Reading accepted; emergency rules run independently of AI explanations."}


@app.get("/api/v1/devices/alert-state")
def device_alert_state(
    patient_id: str = Query(min_length=1, max_length=64),
    x_device_token: str | None = Header(default=None, alias="X-Device-Token"),
):
    expected = settings.device_ingest_token
    if not expected or not x_device_token or not secrets.compare_digest(x_device_token, expected):
        raise HTTPException(status_code=401, detail="Invalid device token")
    if not db.patients.find_one({"patient_id": patient_id}):
        raise HTTPException(status_code=404, detail="Device patient is not registered")
    result = emergency_status(patient_id)
    events = result["active_events"]
    primary = events[0] if events else None
    state = result["monitoring_status"]
    alarm_active = bool(primary and primary.get("local_alarm_state") == "active" and primary.get("state") in {"critical", "warning"})
    if primary and primary.get("severity") == "critical":
        led_color = "red"
        alarm_pattern = "critical" if alarm_active else "silent"
    elif primary:
        led_color = "amber"
        alarm_pattern = "warning" if alarm_active else "silent"
    elif state == "normal_verified":
        led_color = "green"
        alarm_pattern = "silent"
    else:
        # Missing or unreliable data is never represented as normal/green.
        led_color = "amber"
        alarm_pattern = "silent"
    return {
        "patient_id": patient_id,
        "monitoring_status": state,
        "led_color": led_color,
        "alarm_active": alarm_active,
        "alarm_pattern": alarm_pattern,
        "event_id": primary.get("event_id") if primary else None,
        "local_alarm_state": primary.get("local_alarm_state") if primary else "silent",
        "snooze_until": primary.get("snooze_until") if primary else None,
        "poll_interval_seconds": max(2, settings.emergency_monitor_interval_seconds),
        "note": "Adapter endpoint only; the existing ESP32 firmware must poll this endpoint and drive its own buzzer/LED pins.",
    }


@app.get("/api/v1/patients/{patient_id}/emergency")
def get_emergency_status(patient_id: str, user: dict = Depends(get_current_user)):
    get_patient_or_404(patient_id, user)
    return emergency_status(patient_id)


@app.get("/api/v1/patients/{patient_id}/emergency-events")
def list_emergency_events(
    patient_id: str,
    active_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    user: dict = Depends(get_current_user),
):
    get_patient_or_404(patient_id, user)
    query = {"patient_id": patient_id}
    if active_only:
        query["status"] = "active"
    rows = list(db.emergency_events.find(query).sort("created_at", DESCENDING).limit(limit))
    return [serialize_document(row) for row in rows]


@app.get("/api/v1/patients/{patient_id}/emergency-contacts")
def get_emergency_contacts(patient_id: str, user: dict = Depends(get_current_user)):
    get_patient_or_404(patient_id, user)
    try:
        rows = list(db.emergency_contacts.find({"patient_id": patient_id}).sort("priority", 1))
        return [{
            "contact_id": row.get("contact_id"),
            "name": decrypt_value(row["name_encrypted"]) if row.get("name_encrypted") else "",
            "relationship": decrypt_value(row["relationship_encrypted"]) if row.get("relationship_encrypted") else "caregiver",
            "priority": row.get("priority", 1),
            "phone": decrypt_phone(row["phone_encrypted"]) if row.get("phone_encrypted") else "",
        } for row in rows]
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.put("/api/v1/patients/{patient_id}/emergency-contacts")
def update_emergency_contacts(patient_id: str, payload: EmergencyContactsUpdate, user: dict = Depends(get_current_user)):
    require_permission(user, "contacts.write")
    get_patient_or_404(patient_id, user)
    try:
        prepared = []
        for contact in payload.contacts:
            item = contact.model_dump()
            phone = item.pop("phone")
            name = item.pop("name")
            relationship = item.pop("relationship")
            item.update({
                "patient_id": patient_id,
                "contact_id": uuid.uuid4().hex,
                "name_encrypted": encrypt_value(name),
                "relationship_encrypted": encrypt_value(relationship),
                "phone_encrypted": encrypt_phone(phone),
                "updated_at": now_utc(),
                "updated_by": user["username"],
            })
            prepared.append(item)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    db.emergency_contacts.delete_many({"patient_id": patient_id})
    if prepared:
        db.emergency_contacts.insert_many(prepared)
    return {"status": "saved", "contact_count": len(prepared), "contacts": [{
        "contact_id": item["contact_id"], "priority": item["priority"],
    } for item in prepared], "note": "Contact names, relationships and phone numbers are encrypted in MongoDB and are not returned by this write endpoint."}


@app.post("/api/v1/patients/{patient_id}/emergency-events/{event_id}/respond")
def person_responds_to_emergency(patient_id: str, event_id: str, payload: PersonResponseRequest, user: dict = Depends(get_current_user)):
    require_permission(user, "emergency.respond")
    get_patient_or_404(patient_id, user)
    if not payload.person_is_responsive:
        raise HTTPException(status_code=422, detail="A response must explicitly confirm responsiveness.")
    active_event = db.emergency_events.find_one({"patient_id": patient_id, "event_id": event_id, "status": "active"})
    if not active_event:
        raise HTTPException(status_code=404, detail="Active emergency event not found")
    if active_event.get("event_type") not in {"inactivity_checkin", "inactivity_no_response", "persistent_vital_abnormality", "sensor_data_missing"}:
        raise HTTPException(status_code=409, detail="A person response can only acknowledge an inactivity or warning event.")
    result = acknowledge_event(patient_id, event_id, "monitored_person", person_response=True)
    if not result:
        raise HTTPException(status_code=404, detail="Active emergency event not found")
    return {"status": "acknowledged_not_resolved", "event": result, "note": "Responsiveness does not by itself prove that an emergency is resolved."}


@app.post("/api/v1/patients/{patient_id}/emergency-events/{event_id}/acknowledge")
def caregiver_acknowledges_emergency(patient_id: str, event_id: str, user: dict = Depends(get_current_user)):
    require_permission(user, "emergency.acknowledge")
    get_patient_or_404(patient_id, user)
    result = acknowledge_event(patient_id, event_id, user["username"])
    if not result:
        raise HTTPException(status_code=404, detail="Active emergency event not found")
    return {"status": "acknowledged_not_resolved", "event": result}


@app.post("/api/v1/patients/{patient_id}/emergency-events/{event_id}/resolve")
def resolve_emergency(patient_id: str, event_id: str, payload: EmergencyResolveRequest, user: dict = Depends(get_current_user)):
    require_permission(user, "emergency.resolve")
    get_patient_or_404(patient_id, user)
    if not payload.safety_confirmed:
        raise HTTPException(status_code=422, detail="Safety must be explicitly confirmed before resolving an event.")
    try:
        result = resolve_event(patient_id, event_id, user["username"], payload.notes)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not result:
        raise HTTPException(status_code=404, detail="Active emergency event not found")
    return {"status": "resolved", "event": result}


@app.get("/api/v1/patients/{patient_id}/symptoms")
def list_symptoms(patient_id: str, limit: int = Query(default=100, ge=1, le=500), user: dict = Depends(get_current_user)):
    get_patient_or_404(patient_id, user)
    return [serialize_document(x) for x in db.symptoms.find({"patient_id": patient_id}).sort("onset_at", DESCENDING).limit(limit)]


@app.post("/api/v1/patients/{patient_id}/symptoms", status_code=201)
def create_symptom(patient_id: str, payload: SymptomCreate, user: dict = Depends(get_current_user)):
    require_permission(user, "symptoms.write")
    get_patient_or_404(patient_id, user)
    record = payload.model_dump()
    record.update({
        "patient_id": patient_id,
        "created_at": now_utc(),
        "source": f"{user.get('role', 'caregiver')}_reported",
        "verification_status": "unverified",
        "synthetic": db.patients.find_one({"patient_id": patient_id}).get("synthetic", False),
    })
    result = db.symptoms.insert_one(record)
    record["id"] = str(result.inserted_id)
    return serialize_document(record)


@app.get("/api/v1/patients/{patient_id}/history")
def list_history(patient_id: str, user: dict = Depends(get_current_user)):
    get_patient_or_404(patient_id, user)
    return [serialize_document(x) for x in db.history.find({"patient_id": patient_id}).sort("created_at", DESCENDING)]


@app.post("/api/v1/patients/{patient_id}/history", status_code=201)
def create_history(patient_id: str, payload: HistoryCreate, user: dict = Depends(get_current_user)):
    require_permission(user, "history.write")
    patient = get_patient_or_404(patient_id, user)
    if payload.category == "diagnosis" and user.get("role") != "doctor":
        security_event(user, "diagnosis.write")
        raise HTTPException(403, "Only an assigned doctor can record a diagnosis")
    record = payload.model_dump()
    if hasattr(record.get("reported_on"), "isoformat"):
        record["reported_on"] = record["reported_on"].isoformat()
    record.update({
        "patient_id": patient_id,
        "created_at": now_utc(),
        "source": f"{user['role']}_entered",
        "created_by": user["username"],
        "verification_status": "unverified",
        "synthetic": patient.get("synthetic", False),
    })
    result = db.history.insert_one(record)
    record["id"] = str(result.inserted_id)
    return serialize_document(record)


def authorize_reports(patient_id, user):
    require_permission(user, "reports.read")
    return get_patient_or_404(patient_id, user)


def find_report(patient_id, report_id, user):
    authorize_reports(patient_id, user)
    record = db.reports.find_one({"patient_id": patient_id, "report_id": report_id})
    if not record:
        raise HTTPException(404, "Report not found")
    return record


@app.get("/api/v1/patients/{patient_id}/reports")
def list_reports(patient_id: str, user: dict = Depends(get_current_user)):
    authorize_reports(patient_id, user)
    return [public_report(x) for x in db.reports.find({"patient_id": patient_id}).sort("created_at", DESCENDING)]


@app.post("/api/v1/patients/{patient_id}/reports", status_code=201)
def upload_report(patient_id: str, file: UploadFile = File(...), category: str = Form("general"), user: dict = Depends(get_current_user)):
    patient = authorize_reports(patient_id, user)
    return store_report(db.reports, patient_id, patient, user, file, category)


@app.get("/api/v1/patients/{patient_id}/reports/{report_id}")
def report_status(patient_id: str, report_id: str, user: dict = Depends(get_current_user)):
    return public_report(find_report(patient_id, report_id, user))


@app.post("/api/v1/patients/{patient_id}/reports/{report_id}/retry")
def retry_report_processing(patient_id: str, report_id: str, user: dict = Depends(get_current_user)):
    return {"report": retry_report(db.reports, find_report(patient_id, report_id, user))}


def report_response(patient_id, report_id, user, disposition):
    record = find_report(patient_id, report_id, user)
    return FileResponse(str(report_path(record)), media_type="application/pdf",
        filename=record.get("original_filename", "report.pdf"), content_disposition_type=disposition,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
                 "Content-Security-Policy": "sandbox"})


@app.get("/api/v1/patients/{patient_id}/reports/{report_id}/download")
def download_report(patient_id: str, report_id: str, user: dict = Depends(get_current_user)):
    return report_response(patient_id, report_id, user, "attachment")


@app.get("/api/v1/patients/{patient_id}/reports/{report_id}/view")
def view_report(patient_id: str, report_id: str, user: dict = Depends(get_current_user)):
    return report_response(patient_id, report_id, user, "inline")


@app.get("/api/v1/patients/{patient_id}/alerts")
def list_alerts(patient_id: str, limit: int = Query(default=100, ge=1, le=500), user: dict = Depends(get_current_user)):
    get_patient_or_404(patient_id, user)
    return [serialize_document(x) for x in db.alerts.find({"patient_id": patient_id}).sort("created_at", DESCENDING).limit(limit)]


@app.post("/api/v1/patients/{patient_id}/alerts/{alert_id}/acknowledge")
def acknowledge_alert(patient_id: str, alert_id: str, user: dict = Depends(get_current_user)):
    require_permission(user, "alerts.acknowledge")
    get_patient_or_404(patient_id, user)
    result = db.alerts.update_one(
        {"patient_id": patient_id, "$or": [{"alert_id": alert_id}, {"_id": _object_id_or_none(alert_id)}]},
        {"$set": {"acknowledged": True, "acknowledged_at": now_utc(), "acknowledged_by": user["username"]}},
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Alert not found")
    return {"status": "acknowledged", "alert_id": alert_id}


def _object_id_or_none(value: str):
    from bson import ObjectId
    try:
        return ObjectId(value)
    except Exception:
        return None


@app.get("/api/v1/patients/{patient_id}/medications")
def list_medications(patient_id: str, user: dict = Depends(get_current_user)):
    get_patient_or_404(patient_id, user)
    return [public_medication(x) if x.get("schema_version") == 2 else {**serialize_document(x), "category": "legacy_unverified", "verification_status": "unverified"} for x in db.medications.find({"patient_id": patient_id, "active": {"$ne": False}}).sort("created_at", DESCENDING)]


@app.post("/api/v1/patients/{patient_id}/medications", status_code=201)
def create_medication(patient_id: str, payload: MedicationCreate, user: dict = Depends(get_current_user)):
    require_permission(user, "medications.write")
    patient = get_patient_or_404(patient_id, user)
    record = payload.model_dump()
    record.update({
        "patient_id": patient_id,
        "created_at": now_utc(),
        "source": f"{user['role']}_entered",
        "created_by": user["username"],
        "verification_status": "unverified",
        "synthetic": patient.get("synthetic", False),
        "active": True,
    })
    result = db.medications.insert_one(record)
    record["id"] = str(result.inserted_id)
    return serialize_document(record)


@app.post("/api/v1/patients/{patient_id}/medications/{medication_id}/events", status_code=201)
def log_medication_event(patient_id: str, medication_id: str, payload: MedicationEventCreate, user: dict = Depends(get_current_user)):
    require_permission(user, "adherence.write")
    get_patient_or_404(patient_id, user)
    medication = db.medications.find_one({"patient_id": patient_id, "$or": [{"medication_id": medication_id}, {"_id": _object_id_or_none(medication_id)}]})
    if not medication:
        raise HTTPException(status_code=404, detail="Medication entry not found")
    if medication.get("schema_version") == 2:
        raise HTTPException(409, "Use structured occurrence adherence API for this medication")
    record = payload.model_dump()
    record.update({"patient_id": patient_id, "medication_id": medication_id, "created_by": user["username"], "source": "legacy_caregiver_report", "scheduled_adherence_verified": False})
    result = db.medication_events.insert_one(record)
    record["id"] = str(result.inserted_id)
    if payload.event == "dose_marked_taken":
        record["note"] = "Caregiver marked the dose as taken; this is not sensor-verified."
    return serialize_document(record)


@app.get("/api/v1/patients/{patient_id}/medication-events")
def list_medication_events(patient_id: str, limit: int = Query(default=100, ge=1, le=500), user: dict = Depends(get_current_user)):
    get_patient_or_404(patient_id, user)
    return [serialize_document(x) for x in db.medication_events.find({"patient_id": patient_id}).sort("recorded_at", DESCENDING).limit(limit)]


@app.post("/api/v1/patients/{patient_id}/explain")
def explain_patient_context(patient_id: str, payload: ExplainRequest, user: dict = Depends(get_current_user)):
    get_patient_or_404(patient_id, user)
    symptoms = list(db.symptoms.find({"patient_id": patient_id}).sort("onset_at", DESCENDING).limit(10))
    history = list(db.history.find({"patient_id": patient_id}).sort("created_at", DESCENDING).limit(10))
    def revalidate_explanation(items):
        recheck_retrieval_sources(patient_id,user,items)
        # Legacy observations also need fresh source checks, not just report citations.
        for collection, rows in [(db.symptoms,symptoms),(db.history,history)]:
            for row in rows:
                if collection.find_one({'_id':row['_id'],'patient_id':patient_id}) != row:
                    raise HTTPException(409, "Explanation evidence changed; request a fresh explanation")
    try:
        result = answer_question(
            patient_id=patient_id,
            question=payload.question,
            top_k=payload.top_k,
            symptom_records=symptoms,
            history_records=history,
            report_retriever=lambda: retrieve_authorized(patient_id,user,payload.question,payload.top_k),
            revalidate=revalidate_explanation,
        )
    except ReportRetrievalUnavailable as exc:
        raise HTTPException(status_code=503, detail="Report retrieval is unavailable") from exc
    except HTTPException:
        raise
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail="Explanation access is unavailable") from exc
    except (FileNotFoundError, ImportError) as exc:
        raise HTTPException(status_code=503, detail="RAG component is not ready") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Explanation context is unavailable") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Explanation could not pass its evidence checks") from exc
    return result


@app.get("/api/v1/system/status")
def system_status(user: dict = Depends(get_current_user)):
    return {
        "service": "lifora",
        "database": "connected",
        "rag": rag_status(),
        "ml": model_status(),
        "emergency_monitoring": {
            "status": "running" if settings.emergency_monitor_interval_seconds >= 1 else "disabled",
            "inactivity_threshold_seconds": settings.inactivity_threshold_seconds,
            "response_timeout_seconds": settings.inactivity_response_timeout_seconds,
            "sensor_stale_after_seconds": settings.sensor_stale_after_seconds,
            "trend_window_seconds": settings.trend_window_seconds,
            "local_alarm_seconds": settings.local_alarm_active_seconds,
            "local_snooze_seconds": settings.local_alarm_snooze_seconds,
            "contact_encryption_configured": bool(settings.emergency_contact_encryption_key),
            "twilio_enabled": settings.twilio_enabled,
            "twilio_credentials_configured": bool(settings.twilio_account_sid and settings.twilio_auth_token and settings.twilio_from_number),
            "sms_enabled": settings.twilio_enabled and settings.emergency_sms_enabled,
            "calls_enabled": settings.twilio_enabled and settings.emergency_calls_enabled,
            "note": "Thresholds are prototype settings and require clinical validation; notifications are opt-in.",
        },
        "privacy": {
            "real_report_uploads_enabled": settings.allow_real_report_uploads,
            "cloud_llm_enabled": settings.allow_cloud_llm,
            "real_data_to_cloud_llm_enabled": settings.allow_real_data_to_cloud_llm,
            "note": "Keep real-data cloud calls disabled until privacy, consent, security and applicable legal requirements are reviewed.",
        },
    }


@app.get("/api/v1/admin/audit")
def admin_audit(limit: int = Query(default=100, ge=1, le=200), user: dict = Depends(get_current_user)):
    require_permission(user, "admin")
    rows = db.admin_audit_logs.find({}, {"actor": 1, "action": 1, "outcome": 1, "created_at": 1, "_id": 0}).sort("created_at", DESCENDING).limit(limit)
    return list(rows)


@app.exception_handler(RequestValidationError)
async def safe_validation_error(request, exc):
    return JSONResponse(status_code=422, content={"detail": [
        {"loc": list(error["loc"]), "msg": error["msg"], "type": error["type"]} for error in exc.errors()
    ]}, headers={"Cache-Control": "no-store"})

@app.middleware("http")
async def private_responses(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
        name = getattr(request.scope.get("route"), "name", "unknown")
        if response.status_code in {401, 403, 422} or (request.method not in {"GET", "HEAD", "OPTIONS"} and response.status_code < 400 and name in ENDPOINT_PERMISSIONS):
            await run_in_threadpool(security_event, getattr(request.state, "audit_user", {}),
                ENDPOINT_PERMISSIONS.get(name, "authentication"), "allowed" if response.status_code < 400 else "denied")
    return response
