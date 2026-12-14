"""Unified clinical projection and recipient-owned interaction APIs."""
from datetime import datetime
from typing import Literal
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import Field
from .schemas import StrictModel
from .config import settings
from .dependencies import get_current_user, require_permission, require_patient_access, patient_query
from . import health_alert_store as store, health_alert_evaluator as evaluator

router=APIRouter(tags=['Unified health alerts'])
KEY=Header(min_length=8,max_length=128,pattern=r'^[A-Za-z0-9_-]+$')
Category=Literal['physiological_emergency','measurement_due','measurement_overdue','medication_non_adherence','health_follow_up']
Severity=Literal['informational','reminder','warning','critical']
Lifecycle=Literal['open','resolved','invalidated']
RecipientState=Literal['unread','read','acknowledged']

class ReceiptAction(StrictModel):
    expected_version:int=Field(ge=0,strict=True)
    action:Literal['read','acknowledge']

class Preferences(StrictModel):
    expected_version:int=Field(ge=0,strict=True)
    in_app:bool=Field(strict=True)
    email:bool=Field(strict=True)

def scope(patient,user):
    require_permission(user,'medical.read');require_patient_access(patient,user)

def own_state(event,user):
    row=store.db.alert_recipients.find_one({'_id':store.identity('receipt',event['alert_id'],user['username'])})
    delivery=[{k:j.get(k) for k in ['channel','status','reason','attempts','next_attempt_at','updated_at']}
        for j in store.db.routine_notification_jobs.find({'alert_id':event['alert_id'],'username':user['username']})]
    return {'state':row['state'] if row else 'unread','version':row['version'] if row else 0,'delivery':delivery}

def command(collection,ident,payload,key,user,fields):
    token=store.identity(user['username'],key)
    digest=store.identity(payload.model_dump(mode='json'))
    def operation(row):
        for entry in row['commands']:
            if entry['key']==token:
                if entry['digest']!=digest:raise HTTPException(409,'Idempotency key reused with changed content')
                return False
        if row['version']!=payload.expected_version:raise HTTPException(409,'Version conflict; refresh')
        row.update(fields(row));row['commands'].append({'key':token,'digest':digest})
        store.audit(row,'recipient_action','user_requested',user['username'])
    return store.change(collection,ident,operation)

def query_events(patients,category,severity,lifecycle,start,end):
    if start and (start.tzinfo is None or start.utcoffset() is None):raise HTTPException(422,'Start requires timezone')
    if end and (end.tzinfo is None or end.utcoffset() is None):raise HTTPException(422,'End requires timezone')
    if start and end and start>=end:raise HTTPException(422,'Start must precede end')
    query={'patient_id':{'$in':patients}}
    if start or end:query['created_at']={**({'$gte':start} if start else {}),**({'$lt':end} if end else {})}
    results=[];scanned=0
    for collection,kind in [(store.db.unified_health_alerts,'routine'),(store.db.emergency_events,'emergency'),(store.db.alerts,'legacy')]:
        for row in collection.find(query).sort([('created_at',-1),('_id',1)]).limit(10001):
            scanned+=1
            if scanned>10000:raise HTTPException(422,'Narrow date range; alert view exceeds 10000 source records')
            event=store.public(row) if kind=='routine' else store.external_projection(row,kind)
            if category and event['category']!=category:continue
            if severity and event['severity']!=severity:continue
            if lifecycle and event['status']!=lifecycle:continue
            results.append(event)
    return sorted(results,key=lambda r:(store.aware(r['created_at']),r['alert_id']),reverse=True)

def page(items,offset,limit):return {'total':len(items),'offset':offset,'items':items[offset:offset+limit]}

@router.get('/api/v1/patients/{patient_id}/health-alerts')
def unified_alerts(patient_id:str,category:Category|None=None,severity:Severity|None=None,lifecycle:Lifecycle|None=None,
    start:datetime|None=None,end:datetime|None=None,offset:int=Query(0,ge=0,le=10000),limit:int=Query(50,ge=1,le=200),user=Depends(get_current_user)):
    scope(patient_id,user)
    return page(query_events([patient_id],category,severity,lifecycle,start,end),offset,limit)

@router.get('/api/v1/patients/{patient_id}/health-alerts/{alert_id}')
def unified_alert_detail(patient_id:str,alert_id:str,user=Depends(get_current_user)):
    scope(patient_id,user);event=store.get_event(patient_id,alert_id)
    return {'alert':store.public(event),'own_notification':own_state(event,user) if store.recipient(user,event) else None}

@router.get('/api/v1/patients/{patient_id}/health-alerts/{alert_id}/history')
def unified_alert_history(patient_id:str,alert_id:str,offset:int=Query(0,ge=0,le=100000),limit:int=Query(50,ge=1,le=200),user=Depends(get_current_user)):
    scope(patient_id,user);event=store.get_event(patient_id,alert_id)
    if alert_id.startswith('emergency:'):
        row=store.db.emergency_events.find_one({'patient_id':patient_id,'event_id':event['source_event_id']})
        # Only event times/types: no contact info, provider errors or private notes.
        items=[{'at':x.get('at'),'action':x.get('kind')} for x in row.get('timeline',[])]
    elif alert_id.startswith('legacy:'):items=[{'at':event['created_at'],'action':'legacy_event_created'}]
    else:items=[{k:v for k,v in x.items() if k!='actor'} for x in event.get('history',[])]
    return page(items,offset,limit)

@router.post('/api/v1/patients/{patient_id}/health-alerts/{alert_id}/receipt')
def change_alert_receipt(patient_id:str,alert_id:str,payload:ReceiptAction,idempotency_key:str=KEY,user=Depends(get_current_user)):
    scope(patient_id,user);event=store.get_event(patient_id,alert_id)
    if not store.recipient(user,event):raise HTTPException(403,'Not an authorized notification recipient')
    row=store.receipt(event,user)
    def fields(current):
        return {'state':'acknowledged' if payload.action=='acknowledge' or current['state']=='acknowledged' else 'read'}
    changed=command(store.db.alert_recipients,row['_id'],payload,idempotency_key,user,fields)
    return {'state':changed['state'],'version':changed['version'],'alert_id':alert_id}

def inbox_rows(user,patient_id,category,severity,lifecycle,state,start,end):
    require_permission(user,'notifications.read')
    if patient_id:scope(patient_id,user)
    query=patient_query(user)
    if patient_id:query={'$and':[query,{'patient_id':patient_id}]}
    patients=[r['patient_id'] for r in store.db.patients.find(query,{'patient_id':1}).limit(1001)]
    if len(patients)>1000:raise HTTPException(422,'Select a patient to narrow inbox scope')
    results=[];prefs=evaluator.preferences(user['username'])
    for event in query_events(patients,category,severity,lifecycle,start,end):
        if not store.recipient(user,event):continue
        if event['source_module'] not in {'emergency_engine','legacy_rule_alerts'} and not prefs['in_app']:continue
        own=own_state(event,user)
        if state and own['state']!=state:continue
        results.append({'alert':event,'notification':own})
    return results

@router.get('/api/v1/notifications')
def notification_inbox(patient_id:str|None=None,category:Category|None=None,severity:Severity|None=None,lifecycle:Lifecycle|None=None,
    state:RecipientState|None=None,start:datetime|None=None,end:datetime|None=None,offset:int=Query(0,ge=0,le=10000),limit:int=Query(50,ge=1,le=200),user=Depends(get_current_user)):
    return page(inbox_rows(user,patient_id,category,severity,lifecycle,state,start,end),offset,limit)

@router.get('/api/v1/notifications/unread-count')
def notification_unread_count(patient_id:str|None=None,user=Depends(get_current_user)):
    return {'count':len(inbox_rows(user,patient_id,None,None,None,'unread',None,None))}

@router.get('/api/v1/notification-preferences')
def routine_notification_preferences(user=Depends(get_current_user)):
    row=evaluator.preferences(user['username'])
    return {k:row[k] for k in ['in_app','email','version']}

@router.post('/api/v1/notification-preferences')
def update_notification_preferences(payload:Preferences,idempotency_key:str=KEY,user=Depends(get_current_user)):
    ident=store.identity(user['username'])
    store.insert(store.db.routine_notification_preferences,{'_id':ident,'username':user['username'],'in_app':True,'email':False,
        'version':0,'created_at':store.now(),'updated_at':store.now(),'history':[],'commands':[]})
    row=command(store.db.routine_notification_preferences,ident,payload,idempotency_key,user,
        lambda _:payload.model_dump(exclude={'expected_version'}))
    return {k:row[k] for k in ['in_app','email','version']}

@router.get('/api/v1/patients/{patient_id}/health-alert-evaluations')
def alert_evaluation_states(patient_id:str,offset:int=Query(0,ge=0,le=100000),limit:int=Query(50,ge=1,le=200),user=Depends(get_current_user)):
    scope(patient_id,user)
    query={'patient_id':patient_id}
    rows=store.db.alert_evaluation_status.find(query,{'_id':0}).sort('source_id',1).skip(offset).limit(limit)
    return {'total':store.db.alert_evaluation_status.count_documents(query),'offset':offset,'items':list(rows)}

@router.get('/api/v1/notifications/operations')
def notification_operations(user=Depends(get_current_user)):
    require_permission(user,'system')
    row=store.db.alert_worker_state.find_one({'_id':'operational'}) or {}
    def counts(collection,key):
        return {r['_id']:r['count'] for r in collection.aggregate([{'$group':{'_id':'$'+key,'count':{'$sum':1}}}])}
    return {'worker':{k:row.get(k) for k in ['state','last_evaluation_at','record_failures']},
        'jobs':counts(store.db.routine_notification_jobs,'status'),'evaluations':counts(store.db.alert_evaluation_status,'state'),
        'external_enabled':settings.routine_external_enabled,
        'worker_enabled':settings.routine_alert_worker_enabled,
        'heartbeat_stale':not row.get('last_evaluation_at') or (store.now()-store.aware(row['last_evaluation_at'])).total_seconds()>2*settings.routine_alert_interval_seconds}
