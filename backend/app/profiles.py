"""Self-service profiles; association authority remains users.patient_ids."""
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response

from .database import db
from .dependencies import get_current_user
from .schemas import ProfileUpdateRequest
from .services.contact_crypto import decrypt_phone, encrypt_phone

router = APIRouter(prefix="/api/v1/profile", tags=["Account profile"])
CARE_ROLES = ["caregiver", "family_member", "doctor"]


def birth_and_age(value, today=None):
    today = today or date.today()
    try:
        birth = date.fromisoformat(str(value)[:10])
        if birth > today or birth.year < 1900:
            return None, None
        return birth.isoformat(), today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))
    except (ValueError, TypeError):
        return None, None


def profile_view(user):
    birth, age = birth_and_age(user.get("date_of_birth"))
    encrypted = user.get("phone_encrypted")
    # Old patient accounts stored their own phone on the owned patient document.
    # Never recover a phone from an unaccepted contact request or email match.
    if not encrypted and user.get("role") == "patient":
        patient = db.patients.find_one({"owner_username": user["username"],
            "patient_id": {"$in": user.get("patient_ids", [])}}, {"phone_encrypted": 1})
        encrypted = (patient or {}).get("phone_encrypted")
    phone, phone_state = None, "missing"
    if encrypted:
        try:
            phone = decrypt_phone(encrypted)
            phone_state = "available"
        except (RuntimeError, ValueError, TypeError):
            phone_state = "unavailable"
    return {
        "user_id": user["username"], "full_name": user.get("full_name", ""),
        "email": user.get("email") or (user["username"] if "@" in user["username"] else None),
        "role": user.get("role"), "is_active": bool(user.get("is_active")),
        "account_status": "active" if user.get("is_active") else "deactivated",
        "created_at": user.get("created_at"), "updated_at": user.get("updated_at"),
        "date_of_birth": birth, "age": age, "gender": user.get("gender", ""),
        "address": user.get("address", ""), "phone": phone, "phone_state": phone_state,
        "hospital_clinic": user.get("hospital_clinic", "") if user.get("role") == "doctor" else None,
        "missing_required_fields": ["phone"] if not phone else [],
    }


@router.get("")
def get_profile(response: Response, user: dict = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    return profile_view(user)


@router.patch("")
def update_profile(payload: ProfileUpdateRequest, response: Response, user: dict = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    if user.get("role") != "doctor" and "hospital_clinic" in payload.model_fields_set:
        raise HTTPException(status_code=403, detail="Hospital or clinic is a doctor profile field")
    changes = payload.model_dump(mode="json", exclude_unset=True)
    if user.get("role") != "doctor":
        changes.pop("hospital_clinic", None)
    try:
        changes["phone_encrypted"] = encrypt_phone(changes.pop("phone"))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Contact encryption is unavailable. Profile was not saved.") from exc
    changes["updated_at"] = datetime.now(timezone.utc)
    result = db.users.update_one({"username": user["username"], "is_active": True}, {"$set": changes})
    if not result.matched_count:
        raise HTTPException(status_code=401, detail="Account is inactive or missing")
    # Keep existing owned patient display/contact fields in sync, leaving medical data intact.
    if user.get("role") == "patient":
        db.patients.update_many({"owner_username": user["username"],
            "patient_id": {"$in": user.get("patient_ids", [])}},
            {"$set": {"display_name": changes["full_name"], "phone_encrypted": changes["phone_encrypted"],
                      "updated_at": changes["updated_at"]}})
    db.admin_audit_logs.insert_one({"actor": user["username"], "target": user["username"],
        "action": "update_own_profile", "details": {"fields": sorted(payload.model_fields_set)},
        "created_at": changes["updated_at"]})
    return profile_view({**user, **changes})


@router.get("/links")
def get_profile_links(response: Response, user: dict = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    role = user.get("role")
    if role not in ["patient", *CARE_ROLES]:
        return {"patients": []}
    patients = []
    query = {"patient_id": {"$in": user.get("patient_ids", [])}}
    for patient in db.patients.find(query, {"patient_id": 1, "display_name": 1}).sort("patient_id", 1):
        pid = patient["patient_id"]
        item = {"patient_id": pid, "display_name": patient.get("display_name", ""), "accounts": []}
        if role == "patient":
            for account in db.users.find({"patient_ids": pid, "role": {"$in": CARE_ROLES}}):
                item["accounts"].append({"user_id": account["username"], "full_name": account.get("full_name", ""),
                    "role": account["role"], "account_status": "active" if account.get("is_active") else "deactivated"})
            # Legacy unverified entries remain unverified, never upgraded to diagnoses.
            item["medical_history"] = [{"name": row.get("name", ""), "category": row.get("category", ""),
                "details": row.get("details", ""), "source": row.get("source", "not_recorded"),
                "verification_status": row.get("verification_status", "unverified"),
                "reported_on": row.get("reported_on")} for row in db.history.find({"patient_id": pid},
                    {"name": 1, "category": 1, "details": 1, "source": 1, "verification_status": 1, "reported_on": 1}).sort("created_at", -1).limit(100)]
        if role in ["patient", "caregiver"]:
            from .main import get_emergency_contacts
            try:
                item["emergency_contacts"] = get_emergency_contacts(pid, user)
            except HTTPException as exc:
                if exc.status_code != 503:
                    raise
                item["emergency_contacts"] = []
                item["emergency_contacts_unavailable"] = True
        if role == "family_member":
            contact = db.patient_contacts.find_one({"patient_id": pid, "email": user.get("email", user["username"]),
                "role": role, "link_status": {"$in": ["linked", "accepted"]}}, {"relationship": 1})
            item["relationship"] = (contact or {}).get("relationship", "")
        patients.append(item)
    return {"patients": patients}
