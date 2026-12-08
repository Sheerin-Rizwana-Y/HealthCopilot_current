"""Add indexes only; never rewrites legacy symptoms or episodes. Explicit --apply required."""
INDEXES = [
    ("episode_patient_id", [("patient_id", 1), ("episode_id", 1)], True),
    ("episode_patient_status_updated", [("patient_id", 1), ("status", 1), ("updated_at", -1), ("episode_id", 1)], False),
    ("episode_patient_updated", [("patient_id", 1), ("updated_at", -1), ("episode_id", 1)], False),
]

def migrate(collection, apply=False):
    if apply:
        for name, keys, unique in INDEXES:
            collection.create_index(keys, name=name, unique=unique)
    return [name for name, _, _ in INDEXES]

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.apply:
        from .database import db
        try:
            migrate(db.symptom_episodes, True)
        except Exception:
            raise SystemExit("Symptom index migration failed; no automatic data cleanup performed") from None
    else:
        print("Planned indexes:", ", ".join(name for name, _, _ in INDEXES))
