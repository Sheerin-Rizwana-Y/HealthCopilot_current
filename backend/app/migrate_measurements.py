"""Optional additive indexes. No database import unless explicitly --apply."""
INDEXES=[('measurement_patient_time',[('patient_id',1),('measured_at',-1),('measurement_id',1)]),
 ('measurement_configuration_time',[('patient_id',1),('configuration_id',1),('measured_at',-1),('measurement_id',1)]),
 ('measurement_period',[('patient_id',1),('configuration_id',1),('period.period_id',1)])]
def migrate(collection,apply=False):
    if apply:
        for name,keys in INDEXES:collection.create_index(keys,name=name)
    return [name for name,_ in INDEXES]
if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    if args.apply:
        from .database import db
        migrate(db.periodic_measurements,True)
    else:print('Planned indexes:',', '.join(migrate(None)))
