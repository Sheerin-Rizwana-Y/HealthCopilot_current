"""Optional performance indexes only; no DB connection without --apply."""
INDEXES = {
    'medical_conditions': [('conditions_patient_review', [('patient_id', 1), ('verification_status', 1), ('condition_id', 1)]),
        ('conditions_patient_status', [('patient_id', 1), ('clinical_status', 1), ('condition_id', 1)])],
    'clinical_notes': [('notes_patient_visibility', [('patient_id', 1), ('visibility', 1), ('note_id', 1)]),
        ('notes_patient_author', [('patient_id', 1), ('reported_by', 1), ('note_id', 1)])],
}

def migrate(database=None, apply=False):
    for collection, indexes in INDEXES.items():
        for name, keys in indexes:
            if apply: database[collection].create_index(keys, name=name)
    return [name for indexes in INDEXES.values() for name, _ in indexes]

if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if args.apply:
        from .database import db
        migrate(db, True)
    else:
        print('Planned indexes:', ', '.join(migrate()))
