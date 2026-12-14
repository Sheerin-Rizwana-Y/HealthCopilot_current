"""PR18 deterministic storage, authorization and minimal public event projections."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib,json
from bson import BSON, ObjectId
from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError
from .database import db
from .permissions import CARE

MAX_BYTES=15*1024*1024

def now():
    value=datetime.now(timezone.utc)
    return value.replace(microsecond=value.microsecond//1000*1000)

def identity(*parts): return hashlib.sha256(json.dumps(parts,sort_keys=True,default=str).encode()).hexdigest()

def aware(value):
    if isinstance(value,str): value=datetime.fromisoformat(value.replace('Z','+00:00'))
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)

def budget(row):
    if len(BSON.encode(row))>MAX_BYTES: raise HTTPException(409,'Alert history capacity reached; history retained')

def insert(collection,row):
    budget(row)
    try: collection.insert_one(deepcopy(row))
    except DuplicateKeyError: pass
    return collection.find_one({'_id':row['_id']})

def change(collection,ident,operation):
    for _ in range(12):
        row=collection.find_one({'_id':ident})
        if row is None: raise HTTPException(404,'Notification record unavailable')
        candidate=deepcopy(row)
        if operation(candidate) is False: return row
        candidate['version']=row['version']+1
        candidate['updated_at']=now()
        budget(candidate)
        if collection.replace_one({'_id':ident,'version':row['version']},candidate).modified_count: return candidate
    raise HTTPException(409,'Concurrent notification change; retry')

def audit_snapshot(row):
    keys=['status','reason','category','source_version','source_reference','evaluation_state','routing_state',
        'state','channel','attempts','next_attempt_at','in_app','email']
    return deepcopy({k:row[k] for k in keys if k in row})


def audit(row,kind,reason,actor='routine_worker'):
    row.setdefault('history',[]).append({'version':row.get('version',0)+1,'at':now(),'action':kind,
        'reason':reason,'actor':actor,'snapshot':audit_snapshot(row)})

def active(user):
    return bool(user and user.get('is_active') is True and user.get('approval_status','active')=='active' and user.get('role') in CARE)

def authorized(user,patient):
    if not active(user) or patient not in (user.get('patient_ids') or []): return False
    query={'patient_id':patient}
    if user['role']=='patient': query['owner_username']=user['username']
    return db.patients.find_one(query,{'_id':1}) is not None

def roles(event):
    return {'measurement_due':['caregiver'],'measurement_overdue':['caregiver','patient'],
        'medication_non_adherence':['family_member','doctor']}.get(event['category'],list(CARE))

def recipient(user,event): return authorized(user,event['patient_id']) and user['role'] in roles(event)

def users_for(event):
    query={'is_active':True,'role':{'$in':roles(event)},'patient_ids':event['patient_id']}
    return (u for u in db.users.find(query) if recipient(u,event))

def public(event):
    keys=['alert_id','patient_id','category','severity','title','message','source_module','source_event_id',
        'source_reference','source_version','created_at','occurred_at','updated_at','status','reason','version',
        'recipient_policy','routing_state','evaluation_state','related_alert_id']
    return {k:event.get(k) for k in keys}

def external_projection(row,kind):
    emergency=kind=='emergency'
    ident='emergency:'+row['event_id'] if emergency else 'legacy:'+str(row['_id'])
    created=row.get('created_at') or now()
    return {'alert_id':ident,'patient_id':row['patient_id'],
        'category':'physiological_emergency' if emergency else 'health_follow_up',
        'severity':row.get('severity','warning') if emergency else {'high':'warning','medium':'reminder','low':'informational'}.get(row.get('severity'),'informational'),
        'title':'Physiological emergency event' if emergency else 'Existing health notification',
        'message':'Review the existing emergency workflow.' if emergency else 'Review the existing rule alert.',
        'source_module':'emergency_engine' if emergency else 'legacy_rule_alerts',
        'source_event_id':row.get('event_id',str(row.get('_id',''))),
        'source_reference':{'kind':'emergency_event' if emergency else 'legacy_alert','id':row.get('event_id',str(row.get('_id','')))},
        'source_version':None,'created_at':created,'occurred_at':created,'updated_at':row.get('updated_at',created),
        'status':'resolved' if row.get('status')=='resolved' else 'open','reason':'source_controlled',
        'version':1,'recipient_policy':'existing_emergency_pipeline' if emergency else 'existing_care_visibility',
        'routing_state':'externally_managed','evaluation_state':'live_projection','related_alert_id':None}

def get_event(patient,ident):
    if ident.startswith('emergency:'):
        row=db.emergency_events.find_one({'patient_id':patient,'event_id':ident[10:]})
        result=external_projection(row,'emergency') if row else None
    elif ident.startswith('legacy:'):
        oid=ident[7:]
        row=db.alerts.find_one({'patient_id':patient,'_id':ObjectId(oid)}) if ObjectId.is_valid(oid) else None
        result=external_projection(row,'legacy') if row else None
    else: result=db.unified_health_alerts.find_one({'patient_id':patient,'_id':ident})
    if result is None: raise HTTPException(404,'Alert unavailable')
    return result

def receipt(event,user):
    ident=identity('receipt',event['alert_id'],user['username'])
    return insert(db.alert_recipients,{'_id':ident,'notification_id':ident,'alert_id':event['alert_id'],
        'patient_id':event['patient_id'],'username':user['username'],'state':'unread','version':0,
        'created_at':now(),'updated_at':now(),'history':[],'commands':[]})
