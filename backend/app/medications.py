"""Patient-scoped medication aggregate: one-document CAS protects schedules and reports."""
from copy import deepcopy
from datetime import date, datetime, time, timezone, timedelta
import hashlib
import json
from zoneinfo import ZoneInfo
from bson import BSON
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pymongo.errors import DuplicateKeyError
from .database import db
from .dependencies import get_current_user, require_permission, require_patient_access
from .serialization import serialize_document
from .medication_schemas import MedicationFields, PrescriptionCreate, MedicationUpdate, Lifecycle, AdherenceReport, AdherenceCorrection
from . import medication_schedule as schedule

router = APIRouter(prefix='/api/v1/patients/{patient_id}', tags=['Medication management'])
KEY = Header(min_length=8, max_length=128, pattern=r'^[A-Za-z0-9_-]+$')
MAX_BYTES = 15 * 1024 * 1024
PRIVATE = {'_id', 'history', 'adherence', 'commands', 'revision'}

def utcnow():
    now = datetime.now(timezone.utc)
    return now.replace(microsecond=now.microsecond//1000*1000)

def scope(patient, user, permission='medical.read'):
    require_permission(user, permission)
    require_patient_access(patient, user)

def snapshot(row):
    return serialize_document({k:v for k,v in row.items() if k not in PRIVATE})

def public(row):
    return {**snapshot(row), 'applicability': schedule.applicable(row, utcnow())}

def get(patient, medication):
    row = db.medications.find_one({'_id': medication, 'patient_id': patient, 'schema_version': 2})
    if row is None: raise HTTPException(404, 'Structured medication not found')
    return row

def command(user, key, payload, action):
    token = hashlib.sha256(json.dumps([user['username'], key]).encode()).hexdigest()
    digest = hashlib.sha256(json.dumps([action, payload.model_dump(mode='json')], sort_keys=True).encode()).hexdigest()
    return token, digest

def replay(row, token, digest):
    for event in row['commands']:
        if event['key'] == token:
            if event['fingerprint'] != digest: raise HTTPException(409, 'Idempotency key reused with changed request')
            return event
    return None

def budget(row):
    if len(BSON.encode(row)) > MAX_BYTES: raise HTTPException(409, 'Medication storage capacity reached; history retained; contact support')

def validate_condition(patient, condition):
    if condition and db.medical_conditions.find_one({'patient_id': patient, 'condition_id': condition}, {'_id':1}) is None:
        raise HTTPException(422, 'Condition unavailable for this patient')

def manager(row, user):
    permission = 'prescriptions.write' if row['category'] == 'doctor_prescribed' else 'personal_medications.write'
    require_permission(user, permission)

def event(row, user, reason, action):
    return {'version': row['version'], 'action': action, 'reason': reason, 'actor': user['username'],
        'actor_role': user['role'], 'recorded_at': row['updated_at'], 'snapshot': snapshot(row)}

def create(patient, payload, key, user, category):
    token, digest = command(user, key, payload, category)
    mid = hashlib.sha256(json.dumps([patient, category, token]).encode()).hexdigest()
    old = db.medications.find_one({'_id': mid, 'patient_id': patient})
    if old is not None:
        replay(old, token, digest)
        return public(old)
    validate_condition(patient, payload.condition_id)
    fields = payload.model_dump(mode='json')
    now = utcnow().isoformat()
    effective = datetime.combine(payload.start_date, time.min, ZoneInfo(payload.schedule.timezone)).astimezone(timezone.utc).isoformat()
    row = {'_id': mid, 'medication_id': mid, 'patient_id': patient, 'schema_version':2, **fields,
        'category':category, 'verification_status': 'doctor_prescribed' if category == 'doctor_prescribed' else 'non_doctor_verified',
        'prescribing_doctor':user['username'] if category == 'doctor_prescribed' else None,
        'prescription_source': fields.get('prescription_source'), 'reported_by':user['username'], 'reporter_role':user['role'],
        'status':'active', 'active':True, 'version':1, 'revision':1, 'effective_at':effective,
        'created_at':now, 'updated_at':now, 'updated_by':user['username'], 'adherence':{},
        'commands':[{'key':token, 'fingerprint':digest, 'result_id':None}]}
    row['history'] = [event(row,user,'Initial record',category)]
    budget(row)
    try: db.medications.insert_one(row)
    except DuplicateKeyError:
        row = get(patient,mid)
        replay(row,token,digest)
    return public(row)

def mutate(patient, mid, payload, key, user, action, operation, manage=False):
    token,digest = command(user,key,payload,action)
    for _ in range(12):
        row = get(patient,mid)
        if manage: manager(row,user)
        old = replay(row,token,digest)
        if old is not None:
            return public(row) if old['result_id'] is None else public_adherence(row['adherence'][old['result_id']])
        candidate = deepcopy(row)
        result_id = operation(candidate)
        candidate['revision'] += 1
        candidate['commands'].append({'key':token,'fingerprint':digest,'result_id':result_id})
        budget(candidate)
        saved = db.medications.replace_one({'_id':mid,'patient_id':patient,'revision':row['revision']},candidate)
        if saved.modified_count:
            return public(candidate) if result_id is None else public_adherence(candidate['adherence'][result_id])
    raise HTTPException(409,'Concurrent medication change; retry the same key and body')

@router.post('/medication-records/personal',status_code=201)
def create_personal_medication(patient_id:str,payload:MedicationFields,idempotency_key:str=KEY,user=Depends(get_current_user)):
    scope(patient_id,user,'personal_medications.write')
    return create(patient_id,payload,idempotency_key,user,'self_reported')

@router.post('/medication-records/prescriptions',status_code=201)
def create_prescription(patient_id:str,payload:PrescriptionCreate,idempotency_key:str=KEY,user=Depends(get_current_user)):
    scope(patient_id,user,'prescriptions.write')
    return create(patient_id,payload,idempotency_key,user,'doctor_prescribed')

@router.get('/medication-records')
def list_medication_records(patient_id:str,offset:int=Query(0,ge=0,le=100000),limit:int=Query(50,ge=1,le=200),user=Depends(get_current_user)):
    scope(patient_id,user)
    return [public(r) for r in db.medications.find({'patient_id':patient_id,'schema_version':2}, {k:0 for k in PRIVATE if k != '_id'}).sort('medication_id',1).skip(offset).limit(limit)]

@router.get('/medication-records/{medication_id}')
def read_medication_record(patient_id:str,medication_id:str,user=Depends(get_current_user)):
    scope(patient_id,user)
    return public(get(patient_id,medication_id))

@router.get('/medication-records/{medication_id}/history')
def medication_version_history(patient_id:str,medication_id:str,offset:int=Query(0,ge=0,le=100000),limit:int=Query(50,ge=1,le=200),user=Depends(get_current_user)):
    scope(patient_id,user)
    return get(patient_id,medication_id)['history'][offset:offset+limit]

@router.post('/medication-records/{medication_id}/updates')
def update_medication_record(patient_id:str,medication_id:str,payload:MedicationUpdate,idempotency_key:str=KEY,user=Depends(get_current_user)):
    scope(patient_id,user,'medications.write')
    def operation(row):
        if row['version'] != payload.expected_version: raise HTTPException(409,'Version conflict; refresh')
        now = utcnow()
        if schedule.applicable(row,now) not in {'active','upcoming'}: raise HTTPException(409,'Closed course cannot be extended; create a new record')
        fields = payload.medication.model_dump(mode='json')
        if fields['start_date'] != row['start_date'] or fields['schedule']['timezone'] != row['schedule']['timezone']:
            raise HTTPException(422,'Start date and timezone are immutable; discontinue and create a new course')
        if payload.medication.end_date and payload.medication.end_date < now.astimezone(ZoneInfo(row['schedule']['timezone'])).date():
            raise HTTPException(422,'Changes cannot backdate course completion')
        validate_condition(patient_id,payload.medication.condition_id)
        row.update(fields)
        row.update(version=row['version']+1,effective_at=(now+timedelta(milliseconds=1)).isoformat(),updated_at=now.isoformat(),updated_by=user['username'])
        row['history'].append(event(row,user,payload.reason,'update'))
    return mutate(patient_id,medication_id,payload,idempotency_key,user,'update',operation,True)

@router.post('/medication-records/{medication_id}/lifecycle')
def change_medication_lifecycle(patient_id:str,medication_id:str,payload:Lifecycle,idempotency_key:str=KEY,user=Depends(get_current_user)):
    scope(patient_id,user,'medications.write')
    def operation(row):
        if row['version'] != payload.expected_version: raise HTTPException(409,'Version conflict; refresh')
        if row['status'] != 'active': raise HTTPException(409,'Course already closed')
        now=utcnow()
        row.update(status=payload.status,active=False,version=row['version']+1,effective_at=(now+timedelta(milliseconds=1)).isoformat(),updated_at=now.isoformat(),updated_by=user['username'])
        row['history'].append(event(row,user,payload.reason,payload.status))
    return mutate(patient_id,medication_id,payload,idempotency_key,user,'lifecycle',operation,True)

def window(start,end):
    if end<start or (end-start).days>365: raise HTTPException(422,'Query must be ordered and at most 366 inclusive local dates')

@router.get('/medication-records/{medication_id}/occurrences')
def medication_occurrences(patient_id:str,medication_id:str,start:date,end:date,offset:int=Query(0,ge=0,le=100000),limit:int=Query(100,ge=1,le=500),user=Depends(get_current_user)):
    scope(patient_id,user)
    window(start,end)
    row=get(patient_id,medication_id)
    items=schedule.outcomes(row,schedule.occurrences(row,start,end),utcnow())
    return {'total':len(items),'offset':offset,'items':items[offset:offset+limit]}

def resolve_occurrence(row,version,oid,scheduled_at,actual_at):
    events=row['history']
    match=next((i for i,e in enumerate(events) if e['version']==version),None)
    if match is None: raise HTTPException(422,'Medication version unavailable')
    snap=events[match]['snapshot']
    if scheduled_at is not None:
        day=scheduled_at.astimezone(ZoneInfo(snap['schedule']['timezone'])).date()
        item=next((x for x in schedule.occurrences(row,day,day) if x['occurrence_id']==oid and x['medication_version']==version and schedule.instant(x['scheduled_at'])==scheduled_at),None)
        if item is None: raise HTTPException(422,'Invalid scheduled occurrence')
        return item
    if snap['schedule']['kind']!='as_needed' or snap['status']!='active' or actual_at is None: raise HTTPException(422,'Scheduled timestamp required')
    day=actual_at.astimezone(ZoneInfo(snap['schedule']['timezone'])).date().isoformat()
    upper=schedule.instant(events[match+1]['snapshot']['effective_at']) if match+1<len(events) else None
    if (actual_at<schedule.instant(snap['effective_at']) or (upper and actual_at>=upper)
        or day<snap['start_date'] or (snap['end_date'] and day>snap['end_date'])
        or oid!=schedule.identity(row['medication_id'],version,actual_at,True)):
        raise HTTPException(422,'Invalid as-needed administration occurrence')
    return {'occurrence_id':oid,'patient_id':row['patient_id'],'medication_id':row['medication_id'],
        'medication_version':version,'scheduled_at':None,'local_date':day,'timezone':snap['schedule']['timezone'],'medication_snapshot':snap}

def validate_outcome(payload,item,now,row):
    due=schedule.instant(item['scheduled_at']) if item['scheduled_at'] else None
    if due and now<due: raise HTTPException(422,'Outcome cannot be recorded before scheduled dose is due')
    if payload.actual_at:
        if payload.actual_at>now: raise HTTPException(422,'Actual administration cannot be in the future')
        closed = [schedule.instant(e['snapshot']['effective_at']) for e in row['history'] if e['snapshot']['status'] != 'active']
        if closed and payload.actual_at >= min(closed): raise HTTPException(422,'Actual administration after course closure')
        # No clinical early/late cutoff: only course bounds are enforced.
        snap=item['medication_snapshot']
        day=payload.actual_at.astimezone(ZoneInfo(snap['schedule']['timezone'])).date().isoformat()
        if day<snap['start_date'] or (snap['end_date'] and day>snap['end_date']): raise HTTPException(422,'Actual administration outside course dates')
    if due is None and payload.status!='taken': raise HTTPException(422,'As-needed supports actual Taken reports only')

def public_adherence(row):
    return {k:v for k,v in row.items() if k!='history'}

def adherence_event(row,user,reason,now):
    return {'version':row['version'],'actor':user['username'],'actor_role':user['role'],'recorded_at':now,
        'reason':reason,'snapshot':public_adherence(row)}

@router.post('/medication-records/{medication_id}/adherence',status_code=201)
def record_medication_adherence(patient_id:str,medication_id:str,payload:AdherenceReport,idempotency_key:str=KEY,user=Depends(get_current_user)):
    scope(patient_id,user,'adherence.write')
    def operation(row):
        if payload.occurrence_id in row['adherence']: raise HTTPException(409,'Occurrence already reported; use correction')
        item=resolve_occurrence(row,payload.medication_version,payload.occurrence_id,payload.scheduled_at,payload.actual_at)
        now=utcnow()
        validate_outcome(payload,item,now,row)
        report={**item, 'adherence_id':payload.occurrence_id,'status':payload.status,'actual_at':payload.actual_at.isoformat() if payload.actual_at else None,
            'reason':payload.reason,'notes':payload.notes,'version':1,'recorded_at':now.isoformat(),'recording_caregiver':user['username'],
            'updated_at':now.isoformat(),'updated_by':user['username']}
        report['history']=[adherence_event(report,user,payload.reason,now.isoformat())]
        row['adherence'][payload.occurrence_id]=report
        return payload.occurrence_id
    return mutate(patient_id,medication_id,payload,idempotency_key,user,'adherence',operation)

@router.post('/medication-records/{medication_id}/adherence/{occurrence_id}/corrections')
def correct_medication_adherence(patient_id:str,medication_id:str,occurrence_id:str,payload:AdherenceCorrection,idempotency_key:str=KEY,user=Depends(get_current_user)):
    scope(patient_id,user,'adherence.write')
    def operation(row):
        report=row['adherence'].get(occurrence_id)
        if report is None: raise HTTPException(404,'Adherence record not found')
        if report['version']!=payload.expected_version: raise HTTPException(409,'Adherence version conflict; refresh')
        now=utcnow()
        validate_outcome(payload,report,now,row)
        if report['scheduled_at'] is None and payload.actual_at.isoformat()!=report['actual_at']:
            raise HTTPException(422,'As-needed occurrence identity fixes actual_at; timestamp correction needs support review')
        report.update(status=payload.status,actual_at=payload.actual_at.isoformat() if payload.actual_at else None,reason=payload.reason,
            notes=payload.notes,version=report['version']+1,updated_at=now.isoformat(),updated_by=user['username'])
        report['history'].append(adherence_event(report,user,payload.reason,now.isoformat()))
        return occurrence_id
    return mutate(patient_id,medication_id,payload,idempotency_key,user,'correction:'+occurrence_id,operation)

@router.get('/medication-records/{medication_id}/adherence')
def medication_adherence_history(patient_id:str,medication_id:str,start:date,end:date,offset:int=Query(0,ge=0,le=100000),limit:int=Query(100,ge=1,le=500),user=Depends(get_current_user)):
    scope(patient_id,user)
    window(start,end)
    row=get(patient_id,medication_id)
    items=sorted([public_adherence(a) for a in row['adherence'].values() if start.isoformat()<=a['local_date']<=end.isoformat()],key=lambda a:(a['local_date'],a['adherence_id']))
    return {'total':len(items),'offset':offset,'items':items[offset:offset+limit]}

@router.get('/medication-records/{medication_id}/adherence/{occurrence_id}/history')
def medication_adherence_corrections(patient_id:str,medication_id:str,occurrence_id:str,offset:int=Query(0,ge=0,le=100000),limit:int=Query(50,ge=1,le=200),user=Depends(get_current_user)):
    scope(patient_id,user)
    report=get(patient_id,medication_id)['adherence'].get(occurrence_id)
    if report is None: raise HTTPException(404,'Adherence record not found')
    return report['history'][offset:offset+limit]

@router.get('/medication-records/{medication_id}/summary')
def medication_summary(patient_id:str,medication_id:str,user=Depends(get_current_user)):
    scope(patient_id,user)
    return schedule.summarize(get(patient_id,medication_id),utcnow())

@router.get('/medication-eligibility')
def medication_eligibility(patient_id:str,offset:int=Query(0,ge=0,le=100000),limit:int=Query(50,ge=1,le=200),user=Depends(get_current_user)):
    scope(patient_id,user)
    query={'patient_id':patient_id,'schema_version':2}
    rows=db.medications.find(query).sort('medication_id',1).skip(offset).limit(limit)
    items, errors = [], []
    now = utcnow()
    scanned = 0
    for row in rows:
        scanned += 1
        try:
            items.append(schedule.summarize(row, now))
        except HTTPException as exc:
            if exc.status_code != 422:
                raise  # Unexpected failures must not masquerade as known query limits.
            errors.append({'patient_id':patient_id,'medication_id':row['medication_id'],
                'medication_version':row['version'],'code':'summary_limit_exceeded',
                'status_code':422,'notification_eligible':None,'eligibility_event_id':None})
    total = db.medications.count_documents(query)
    return {'total':total,'offset':offset,'items':items,'errors':errors,'complete':not errors,
        'as_of':now.isoformat(),'next_offset':offset+scanned if offset+scanned < total else None}
