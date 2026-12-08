"""Patient-scoped episodes with atomic, append-only embedded observations."""
import hashlib
import json
import uuid
from bson import BSON
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from .database import db
from .dependencies import get_current_user, require_patient_access, require_permission
from .serialization import serialize_document
from .symptom_schemas import EpisodeCreate, ObservationCreate, EpisodeResolve, parse_time, utcnow

router = APIRouter(prefix="/api/v1/patients/{patient_id}/symptom-episodes", tags=["Symptom episodes"])
# Below MongoDB's 16 MiB ceiling; reserve 128 KiB for final resolution.
MAX_HISTORY_BYTES = 15 * 1024 * 1024
RESOLUTION_RESERVE_BYTES = 128 * 1024
PAIN_FIELDS = ["pain_characteristics", "pain_triggers", "relieving_factors",
    "mobility_impact", "sleep_impact", "daily_activity_impact", "pain_pattern"]

def scope(patient_id, user, write=False):
    require_permission(user, "episodes.write" if write else "medical.read")
    require_patient_access(patient_id, user)

def command(key, user, payload, operation):
    token = hashlib.sha256((user["username"] + ":" + key).encode()).hexdigest()
    digest = hashlib.sha256(json.dumps({"operation": operation, "body": payload.model_dump(mode="json", exclude_unset=True)}, sort_keys=True).encode()).hexdigest()
    return token, digest

def get_episode(patient_id, episode_id):
    row = db.symptom_episodes.find_one({"patient_id": patient_id, "episode_id": episode_id})
    if not row:
        raise HTTPException(404, "Episode not found")
    return row

def event_view(event):
    return {k: v for k, v in event.items() if k not in {"command_key", "fingerprint"}}

def episode_view(row):
    fields = ["episode_id", "patient_id", "name", "category", "body_location", "side", "onset_at", "onset_precision",
        "severity", "pain_score", "temperature", "temperature_unit", "description", "notes", "occurrence_pattern",
        "status", "reported_by", "reporter_role", "created_at", "updated_at", "resolved_at", "verification_status",
        "previous_episode_id", "version"] + PAIN_FIELDS
    result = {k: row.get(k) for k in fields}
    end = row.get("resolved_at") or utcnow()
    result["duration_seconds"] = max(0, int((end - row["onset_at"]).total_seconds()))
    result["duration_is_approximate"] = row["onset_precision"] == "date"
    return serialize_document(result)

def replay(row, token, digest):
    event = next((e for e in row["observations"] if e["command_key"] == token), None)
    if event:
        if event["fingerprint"] != digest:
            raise HTTPException(409, "Idempotency key was already used for a different request")
        return episode_view(row)
    return None

def observation(user, token, digest, fields, version, kind, now, reported_fields):
    return {"observation_id": uuid.uuid4().hex, "kind": kind, "version": version,
        "reported_by": user["username"], "reporter_role": user["role"], "recorded_at": now,
        "command_key": token, "fingerprint": digest, "reported_fields": sorted(reported_fields), **fields}

@router.post("", status_code=201)
def create_symptom_episode(patient_id: str, payload: EpisodeCreate,
    idempotency_key: str = Header(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9_-]+$"), user=Depends(get_current_user)):
    scope(patient_id, user, True)
    token, digest = command(idempotency_key, user, payload, "create")
    identity = hashlib.sha256((patient_id + ":" + token).encode()).hexdigest()
    existing = db.symptom_episodes.find_one({"_id": identity, "patient_id": patient_id})
    if existing:
        return replay(existing, token, digest)
    fields = payload.model_dump()
    onset = parse_time(payload.onset_at)
    if payload.previous_episode_id:
        previous = get_episode(patient_id, payload.previous_episode_id)
        if previous["status"] != "resolved" or onset < previous["resolved_at"]:
            raise HTTPException(409, "Recurrence must follow a resolved episode")
    now = utcnow()
    fields.update(onset_at=onset, onset_precision="date" if len(payload.onset_at) == 10 else "datetime",
        status="active", resolved_at=None, verification_status="unverified")
    row = {"_id": identity, **fields, "episode_id": uuid.uuid4().hex, "patient_id": patient_id,
        "reported_by": user["username"], "reporter_role": user["role"], "created_at": now, "updated_at": now,
        "version": 1, "observations": [observation(user, token, digest, fields, 1, "created", now, payload.model_fields_set)]}
    try:
        db.symptom_episodes.insert_one(row)
    except DuplicateKeyError:
        existing = db.symptom_episodes.find_one({"_id": identity, "patient_id": patient_id})
        if not existing:
            raise HTTPException(409, "Episode conflict; retry with the same key") from None
        return replay(existing, token, digest)
    return episode_view(row)

@router.get("")
def list_symptom_episodes(patient_id: str, status: str = Query(default="all", pattern=r"^(all|active|improving|worsening|resolved|ongoing)$"),
    limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0, le=100000), user=Depends(get_current_user)):
    scope(patient_id, user)
    query = {"patient_id": patient_id}
    if status == "ongoing":
        query["status"] = {"$in": ["active", "improving", "worsening"]}
    elif status != "all":
        query["status"] = status
    rows = db.symptom_episodes.find(query, {"observations": 0}).sort([("updated_at", -1), ("episode_id", 1)]).skip(offset).limit(limit)
    return [episode_view(row) for row in rows]

@router.get("/{episode_id}")
def read_symptom_episode(patient_id: str, episode_id: str, user=Depends(get_current_user)):
    scope(patient_id, user)
    return episode_view(get_episode(patient_id, episode_id))

@router.get("/{episode_id}/observations")
def list_symptom_observations(patient_id: str, episode_id: str, offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200), user=Depends(get_current_user)):
    scope(patient_id, user)
    row = get_episode(patient_id, episode_id)
    return [serialize_document(event_view(event)) for event in row["observations"][offset:offset+limit]]

def append(patient_id, episode_id, payload, key, user, resolving=False):
    scope(patient_id, user, True)
    token, digest = command(key, user, payload, "resolve" if resolving else "observe")
    row = get_episode(patient_id, episode_id)
    duplicate = replay(row, token, digest)
    if duplicate:
        return duplicate
    if row["status"] == "resolved" or row["version"] != payload.expected_version:
        raise HTTPException(409, "Episode is resolved or changed; refresh before updating")
    now = utcnow()
    fields = payload.model_dump(exclude_unset=True, exclude={"expected_version"})
    if resolving:
        resolved = payload.resolved_at or now
        if resolved < row["onset_at"] or resolved < row["created_at"]:
            raise HTTPException(422, "Resolution cannot precede onset or episode creation")
        fields.update(status="resolved", resolved_at=resolved)
    else:
        if not fields.get("notes", "").strip() and all(row.get(k) == v for k, v in fields.items()):
            raise HTTPException(422, "No meaningful change supplied")
        # Both measurement fields must be updated/cleared together.
        if {"temperature", "temperature_unit"} & payload.model_fields_set:
            if not {"temperature", "temperature_unit"} <= payload.model_fields_set:
                raise HTTPException(422, "Update temperature and unit together")
    state = {k: fields.get(k, row.get(k)) for k in (["status", "severity", "pain_score", "temperature", "temperature_unit", "notes", "resolved_at"] + PAIN_FIELDS)}
    event = observation(user, token, digest, state, row["version"]+1, "resolved" if resolving else "progress", now, payload.model_fields_set - {"expected_version"})
    candidate = {**row, **fields, "updated_at": now, "version": row["version"]+1,
        "observations": [*row["observations"], event]}
    budget = MAX_HISTORY_BYTES if resolving else MAX_HISTORY_BYTES - RESOLUTION_RESERVE_BYTES
    if len(BSON.encode(candidate)) > budget:
        raise HTTPException(409, "Episode storage limit reached; history retained; contact administrator")
    changed = db.symptom_episodes.find_one_and_update(
        {"patient_id": patient_id, "episode_id": episode_id, "version": payload.expected_version, "status": {"$ne": "resolved"}},
        {"$set": {**fields, "updated_at": now}, "$inc": {"version": 1}, "$push": {"observations": event}},
        return_document=ReturnDocument.AFTER)
    if not changed:
        duplicate = replay(get_episode(patient_id, episode_id), token, digest)
        if duplicate:
            return duplicate
        raise HTTPException(409, "Episode changed; refresh before updating")
    return episode_view(changed)

@router.post("/{episode_id}/observations")
def add_symptom_observation(patient_id: str, episode_id: str, payload: ObservationCreate,
    idempotency_key: str = Header(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9_-]+$"), user=Depends(get_current_user)):
    return append(patient_id, episode_id, payload, idempotency_key, user)

@router.post("/{episode_id}/resolve")
def resolve_symptom_episode(patient_id: str, episode_id: str, payload: EpisodeResolve,
    idempotency_key: str = Header(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9_-]+$"), user=Depends(get_current_user)):
    return append(patient_id, episode_id, payload, idempotency_key, user, True)
