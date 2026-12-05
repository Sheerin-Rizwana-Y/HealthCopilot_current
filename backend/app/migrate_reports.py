"""Explicit additive migration; default is a read-only count check. Back up before --apply."""
import argparse

from .database import db
from .services.reports import INDEX_NAME


def migrate(collection, apply=False):
    duplicates = list(collection.aggregate([
        {"$match": {"sha256": {"$type": "string"}}},
        {"$group": {"_id": {"patient": "$patient_id", "digest": "$sha256"}, "n": {"$sum": 1}}},
        {"$match": {"n": {"$gt": 1}}}, {"$count": "groups"},
    ]))
    count = duplicates[0]["groups"] if duplicates else 0
    print(f"Duplicate patient/digest groups: {count}")
    if count:
        raise ValueError("Resolve duplicate report records with owner approval before migration; no records changed")
    if apply:
        collection.create_index([("patient_id", 1), ("sha256", 1)], unique=True,
            partialFilterExpression={"sha256": {"$type": "string"}}, name=INDEX_NAME)
        collection.create_index([("index_status", 1), ("created_at", 1)], name="report_queue_status")
        collection.create_index([("patient_id", 1), ("report_id", 1)], name="report_lookup")
        print("Report indexes applied. Existing records and files preserved.")
    else:
        print("Read-only check complete; use --apply only after backup and approval.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        migrate(db.reports, args.apply)
    except Exception:
        raise SystemExit("Report migration failed; check connectivity, duplicate counts and index definitions. No automatic cleanup performed.") from None
