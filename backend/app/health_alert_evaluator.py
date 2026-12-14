"""Separate routine evaluator. Emergency engine and its delivery jobs are untouched."""
from datetime import timedelta
import uuid
from fastapi import HTTPException
from pymongo import ReturnDocument
from . import health_alert_store as store, health_alert_sources as sources, medication_schedule
from .config import settings

def status(kind,ident,patient,code,incomplete=False):
    store.db.alert_evaluation_status.update_one({'_id':store.identity(kind,ident)}, {'$set':{
        'source_module':kind,'source_id':ident,'patient_id':patient,'state':code,
        'incomplete':incomplete,'evaluated_at':store.now()}},upsert=True)

def activation():
    return store.insert(store.db.alert_worker_state,{'_id':'activation','version':1,
        'started_at':store.now(),'backfill_days':settings.routine_alert_backfill_days})

def make_event(patient,source,source_event,ref,version,category,occurred):
    ident=store.identity('routine',patient,source,source_event)
    now=store.now()
    row={'_id':ident,'alert_id':ident,'patient_id':patient,'source_module':source,'source_event_id':source_event,
        'source_reference':ref,'source_version':version,'category':category,
        'severity':'warning' if category=='medication_non_adherence' else 'reminder',
        'title':'Confirmed missed-medication days' if category=='medication_non_adherence' else 'Periodic measurement reminder',
        'message':'Review the authorized source record in LIFORA. This routine alert is not an emergency.',
        'status':'open','reason':'authoritative_source','recipient_policy':'current_associations_v1',
        'routing_state':'pending','evaluation_state':'complete','created_at':now,'occurred_at':occurred,
        'updated_at':now,'version':1,'history':[{'version':1,'at':now,'action':'created','reason':'authoritative_source','actor':'routine_worker'}],
        'related_alert_id':None}
    if source=='medications':
        previous=store.db.unified_health_alerts.find_one({'patient_id':patient,'source_module':source,
            'source_reference.id':ref['id'],'_id':{'$ne':ident},
            'source_reference.streak_start_date':{'$lte':ref['latest_confirmed_missed_day']},
            'source_reference.latest_confirmed_missed_day':{'$gte':ref['streak_start_date']}},sort=[('created_at',-1)])
        if previous:row['related_alert_id']=previous['alert_id']
    row['history'][0]['snapshot']=store.audit_snapshot(row)
    return store.insert(store.db.unified_health_alerts,row)

def reconcile(ident):
    def operation(row):
        try:
            fresh=sources.fresh(store.db,row,store.now())
            fresh['evaluation_state']='complete'
        except Exception:
            fresh={'evaluation_state':'failed'}
        if all(row.get(k)==v for k,v in fresh.items()):return False
        row.update(fresh)
        store.audit(row,'source_reconciliation',fresh.get('reason','source_evaluation_failed'))
    return store.change(store.db.unified_health_alerts,ident,operation)

def preferences(username):
    return store.db.routine_notification_preferences.find_one({'_id':store.identity(username)}) or {'in_app':True,'email':False,'version':0}

def previous_delivery(event,username,channel):
    related=event.get('related_alert_id');seen=set()
    while related:
        if related in seen or len(seen)>=100:
            raise HTTPException(409,'Corrected streak chain requires review')
        seen.add(related)
        prior=store.db.routine_notification_jobs.find_one({'alert_id':related,'username':username,
            'channel':channel,'status':{'$in':['delivered','unknown','processing']}})
        if prior:return prior
        parent=store.db.unified_health_alerts.find_one({'_id':related})
        related=parent.get('related_alert_id') if parent else None
    return None


def reconcile_recipients(event):
    count=0
    if event['status']=='open' and event['evaluation_state']=='complete':
        for user in store.users_for(event):
            count+=1
            store.receipt(event,user)
            prefs=preferences(user['username'])
            for channel in ['in_app','email']:
                ident=store.identity('delivery',event['alert_id'],user['username'],channel)
                suppressed=not prefs[channel] or (channel=='email' and not settings.routine_external_enabled)
                prior=previous_delivery(event,user['username'],channel)
                row={'_id':ident,'job_id':ident,'alert_id':event['alert_id'],'patient_id':event['patient_id'],
                    'username':user['username'],'channel':channel,'status':'suppressed' if suppressed or prior else 'pending',
                    'reason':('related_delivery_in_progress' if prior and prior['status']=='processing' else
                        'overlapping_corrected_streak' if prior else 'channel_disabled' if suppressed else 'queued'),
                    'attempts':0,'next_attempt_at':store.now(),'version':1,'created_at':store.now(),'updated_at':store.now(),
                    'lease_until':None,'lease_token':None,'phase':None,'history':[]}
                store.insert(store.db.routine_notification_jobs,row)
    state=('evaluation_unavailable' if event['evaluation_state']!='complete' else
        'authorized_recipients' if count else 'no_authorized_recipient' if event['status']=='open' else 'event_closed')
    def update(row):
        if row.get('routing_state')==state:return False
        row['routing_state']=state;store.audit(row,'routing',state)
    store.change(store.db.unified_health_alerts,event['alert_id'],update)
    # Jobs are independently reconciled by delivery scans, including cancelled events.

def evaluate_medication(row,floor):
    result=medication_schedule.summarize(row,store.now())
    if result['notification_eligible']:
        ref={'kind':'medication','id':row['medication_id'],'streak_start_date':result['streak_start_date'],
            'latest_confirmed_missed_day':result['latest_confirmed_missed_day'],
            'confirmed_missed_day_streak':result['confirmed_missed_scheduled_days'],'policy':result['policy']}
        event=make_event(row['patient_id'],'medications',result['eligibility_event_id'],ref,row['version'],
            'medication_non_adherence',store.aware(result['as_of']))
        reconcile_recipients(reconcile(event['alert_id']))
    return False

def evaluate_configuration(row,floor):
    periods,incomplete=sources.measurement_candidates(store.db,row,store.now(),floor)
    for period,state in periods:
        if state not in {'measurement_due','measurement_overdue'}:continue
        ref={'kind':'measurement_period','id':row['configuration_id'],'period':period}
        event=make_event(row['patient_id'],'periodic_measurements',period['period_id'],ref,period['configuration_version'],state,period['start'])
        reconcile_recipients(reconcile(event['alert_id']))
    return incomplete

def evaluate_record(kind,row,floor):
    ident=row['medication_id'] if kind=='medications' else row['configuration_id']
    key=store.identity('evaluation_lock',kind,ident);token=uuid.uuid4().hex;now=store.now()
    store.insert(store.db.alert_worker_state,{'_id':key,'version':1,'lease_until':now-timedelta(seconds=1)})
    lock=store.db.alert_worker_state.find_one_and_update({'_id':key,'lease_until':{'$lte':now}},
        {'$set':{'lease_until':now+timedelta(seconds=120),'token':token}},return_document=ReturnDocument.AFTER)
    if lock is None:return 'busy'
    try:
        # Refresh after the claim; never evaluate the cursor's stale snapshot.
        collection=store.db.medications if kind=='medications' else store.db.monitoring_configurations
        fresh=collection.find_one({'_id':row['_id'],'patient_id':row['patient_id']})
        if fresh is None:return 'unavailable'
        incomplete=(evaluate_medication if kind=='medications' else evaluate_configuration)(fresh,floor)
        status(kind,ident,row['patient_id'],'incomplete' if incomplete else 'complete',incomplete)
        return 'incomplete' if incomplete else 'complete'
    except Exception:
        status(kind,ident,row['patient_id'],'failed',True)
        return 'failed'
    finally:
        store.db.alert_worker_state.update_one({'_id':key,'token':token},{'$set':{'lease_until':store.now()}})

def scan(kind,collection,query,batch,callback):
    key='cursor:'+kind
    state=store.insert(store.db.alert_worker_state,{'_id':key,'version':1,'after':None})
    selected=dict(query)
    if state['after'] is not None:selected['_id']={'$gt':state['after']}
    rows=list(collection.find(selected).sort('_id',1).limit(batch))
    for row in rows:
        try:callback(row)
        except Exception:
            store.db.alert_worker_state.update_one({'_id':'operational'}, {'$inc':{'record_failures':1}},upsert=True)
    after=rows[-1]['_id'] if len(rows)==batch else None
    # CAS cursor: overlaps may repeat work, never advance past an unexamined record.
    store.db.alert_worker_state.update_one({'_id':key,'version':state['version']},{'$set':{'after':after},'$inc':{'version':1}})
    return len(rows)

def evaluate_once(batch=None):
    batch=batch or settings.routine_alert_batch_size
    if not 1<=batch<=200:raise ValueError('Batch size must be 1..200')
    initial=activation();floor=store.aware(initial['started_at'])-timedelta(days=initial['backfill_days'])
    counts={}
    counts['medications']=scan('medications',store.db.medications,{'schema_version':2},batch,lambda r:evaluate_record('medications',r,floor))
    counts['configurations']=scan('configurations',store.db.monitoring_configurations,{},batch,lambda r:evaluate_record('configurations',r,floor))
    counts['reconciled']=scan('events',store.db.unified_health_alerts,{},batch,lambda r:reconcile_recipients(reconcile(r['alert_id'])))
    store.db.alert_worker_state.update_one({'_id':'operational'},{'$set':{'last_evaluation_at':store.now(),'state':'running'}},upsert=True)
    return counts
