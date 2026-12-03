from __future__ import annotations

from pymongo import MongoClient, ASCENDING, DESCENDING
from pymongo.errors import DuplicateKeyError, ServerSelectionTimeoutError

from .config import settings
import logging

logger = logging.getLogger(__name__)

client = MongoClient(
    settings.mongo_uri,
    serverSelectionTimeoutMS=3500,
    connectTimeoutMS=3500,
    tz_aware=True,
)
db = client[settings.mongo_db]


def init_database() -> None:
    """Ping MongoDB and create query indexes; fail clearly if DB is unavailable."""
    try:
        client.admin.command("ping")
    except ServerSelectionTimeoutError as exc:
        raise RuntimeError(
            "MongoDB is not reachable. Start MongoDB with 'docker compose up -d mongodb' "
            "or configure MONGO_URI in the project-root .env file."
        ) from exc

    db.users.create_index([("username", ASCENDING)], unique=True)
    # Backfill email on existing email-style usernames without changing user IDs,
    # passwords, roles, patient assignments, or any patient data.
    for existing in db.users.find({}, {"username": 1, "email": 1}):
        raw_email = existing.get("email")
        if not raw_email:
            raw_email = str(existing.get("username", "")).strip()
        normalized_email = raw_email.strip().lower() if isinstance(raw_email, str) and "@" in raw_email else None
        if normalized_email and existing.get("email") != normalized_email:
            db.users.update_one({"_id": existing["_id"]}, {"$set": {"email": normalized_email}})
    try:
        db.users.create_index([("email", ASCENDING)], unique=True, partialFilterExpression={"email": {"$type": "string"}})
    except DuplicateKeyError:
        # Keep startup available for legacy databases with duplicate email values;
        # registration still checks both username and email before inserting.
        logger.exception("Could not create unique email index: resolve duplicate legacy email fields")
    db.patients.create_index([("patient_id", ASCENDING)], unique=True)
    db.patient_contacts.create_index([("patient_id", ASCENDING), ("role", ASCENDING)], unique=True)
    db.patient_contacts.create_index([("contact_id", ASCENDING)], unique=True)
    db.patient_contacts.create_index([("email", ASCENDING)])
    db.invitations.create_index([("invitation_id", ASCENDING)], unique=True)
    db.invitations.create_index([("token_hash", ASCENDING)], unique=True, sparse=True)
    db.invitations.create_index([("status", ASCENDING), ("expires_at", ASCENDING)])
    db.admin_audit_logs.create_index([("created_at", DESCENDING)])
    db.vitals.create_index([("patient_id", ASCENDING), ("recorded_at", DESCENDING)])
    db.symptoms.create_index([("patient_id", ASCENDING), ("onset_at", DESCENDING)])
    db.reports.create_index([("patient_id", ASCENDING), ("created_at", DESCENDING)])
    db.alerts.create_index([("patient_id", ASCENDING), ("created_at", DESCENDING)])
    db.history.create_index([("patient_id", ASCENDING), ("created_at", DESCENDING)])
    db.medications.create_index([("patient_id", ASCENDING), ("created_at", DESCENDING)])
    db.medication_events.create_index([("patient_id", ASCENDING), ("recorded_at", DESCENDING)])
    db.emergency_events.create_index([("patient_id", ASCENDING), ("status", ASCENDING), ("updated_at", DESCENDING)])
    db.emergency_events.create_index([("event_id", ASCENDING)], unique=True)
    # At most one unresolved emergency event per patient, even with concurrent sensor packets.
    db.emergency_events.create_index(
        [("patient_id", ASCENDING), ("active_key", ASCENDING)],
        unique=True,
        partialFilterExpression={"status": "active"},
    )
    db.monitoring_state.create_index([("patient_id", ASCENDING)], unique=True)
    db.emergency_contacts.create_index([("patient_id", ASCENDING), ("priority", ASCENDING)])
    db.emergency_contacts.create_index([("contact_id", ASCENDING)], unique=True)
    db.notification_jobs.create_index([("idempotency_key", ASCENDING)], unique=True)
    db.notification_jobs.create_index([("status", ASCENDING), ("next_attempt_at", ASCENDING)])


def close_database() -> None:
    client.close()
