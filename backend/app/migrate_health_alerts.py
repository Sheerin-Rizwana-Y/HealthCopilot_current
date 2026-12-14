"""DB-free optional performance index plan. Built-in _id supplies uniqueness."""
INDEXES={
 'unified_health_alerts':[('health_alert_patient_time',[('patient_id',1),('created_at',-1)]),('health_alert_source',[('source_module',1),('source_reference.id',1)])],
 'alert_recipients':[('health_alert_recipient',[('username',1),('alert_id',1)])],
 'routine_notification_jobs':[('routine_job_state',[('status',1),('_id',1)])],
 'alert_evaluation_status':[('health_evaluation_patient',[('patient_id',1),('source_id',1)])]}
def migrate(database=None,apply=False):
    if apply:
        for collection,indexes in INDEXES.items():
            for name,keys in indexes:database[collection].create_index(keys,name=name)
    return [name for indexes in INDEXES.values() for name,_ in indexes]
if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    if args.apply:
        from .database import db
        migrate(db,True)
    else:print('Optional indexes:',', '.join(migrate()))
