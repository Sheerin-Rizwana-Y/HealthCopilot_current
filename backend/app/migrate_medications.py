"""Optional additive medication index plan; no DB connection without --apply."""
INDEXES = [('medications_patient_schema', [('patient_id',1),('schema_version',1),('medication_id',1)])]

def migrate(database=None, apply=False):
    if apply:
        for name, keys in INDEXES: database.medications.create_index(keys,name=name)
    return [name for name,keys in INDEXES]

if __name__ == '__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    if args.apply:
        from .database import db
        migrate(db,True)
    else:
        print('Optional indexes:', ', '.join(migrate()))
        print('Required uniqueness: built-in Mongo _id. Occurrences and commands use medication revision CAS; no new unique index or data conversion.')
