"""One immutable identity per patient/parameter/context; atomic version history."""
import hashlib
import json
from datetime import datetime,timezone
from bson import BSON
from fastapi import APIRouter,Depends,Header,HTTPException,Query
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from .database import db
from .dependencies import get_current_user,require_permission,require_patient_access
from .serialization import serialize_document
from .monitoring_schemas import MonitoringCreate,MonitoringUpdate,MonitoringStatus,validate_parameter

router=APIRouter(prefix='/api/v1/patients/{patient_id}/monitoring-configurations',tags=['Monitoring configurations'])
MAX_BYTES=15*1024*1024
DEACTIVATION_RESERVE=256*1024

def scope(patient,user,write=False):
    require_permission(user,'monitoring.write' if write else 'medical.read')
    require_patient_access(patient,user)

def command(user,key,payload,action):
    token=hashlib.sha256((user['username']+':'+key).encode()).hexdigest()
    fingerprint=hashlib.sha256(json.dumps({'action':action,'body':payload.model_dump(mode='json',exclude_unset=True)},sort_keys=True).encode()).hexdigest()
    return token,fingerprint

def view(row):
    return serialize_document({k:v for k,v in row.items() if k not in {'_id','history'}})

def get(patient,config_id):
    row=db.monitoring_configurations.find_one({'patient_id':patient,'configuration_id':config_id})
    if row is None:
        raise HTTPException(404,'Configuration not found')
    return row

def replay(row,token,fingerprint):
    for event in row['history']:
        if event['command_key']==token:
            if event['fingerprint']!=fingerprint:
                raise HTTPException(409,'Idempotency key already used for a different request')
            return view(row)
    return None

def event(row,user,token,fingerprint,action,now):
    return {'version':row['version'],'action':action,'recorded_at':now,
        'doctor':user['username'],'command_key':token,'fingerprint':fingerprint,
        'snapshot':view(row)}

@router.post('',status_code=201)
def create_monitoring_configuration(patient_id:str,payload:MonitoringCreate,
    idempotency_key:str=Header(min_length=8,max_length=128,pattern=r'^[A-Za-z0-9_-]+$'),user=Depends(get_current_user)):
    scope(patient_id,user,True)
    validate_parameter(payload.parameter_id,payload.context,payload.configuration)
    identity=hashlib.sha256(json.dumps([patient_id,payload.parameter_id,payload.context]).encode()).hexdigest()
    token,fingerprint=command(user,idempotency_key,payload,'create')
    old=db.monitoring_configurations.find_one({'_id':identity,'patient_id':patient_id})
    if old:
        result=replay(old,token,fingerprint)
        if result:return result
        raise HTTPException(409,'Configuration already exists; update or reactivate it')
    now=datetime.now(timezone.utc)
    row={'_id':identity,'configuration_id':identity,'patient_id':patient_id,
        'parameter_id':payload.parameter_id,'context':payload.context,
        'configuration':payload.configuration.model_dump(mode='json'),'status':payload.status,
        'configuring_doctor':user['username'],'updated_by':user['username'],
        'created_at':now,'updated_at':now,'version':1}
    row['history']=[event(row,user,token,fingerprint,'create',now)]
    try:db.monitoring_configurations.insert_one(row)
    except DuplicateKeyError:
        result=replay(get(patient_id,identity),token,fingerprint)
        if result:return result
        raise HTTPException(409,'Configuration already exists') from None
    return view(row)

@router.get('')
def list_monitoring_configurations(patient_id:str,status:str=Query(default='active',pattern=r'^(active|inactive|all)$'),
    offset:int=Query(default=0,ge=0,le=100000),limit:int=Query(default=50,ge=1,le=200),user=Depends(get_current_user)):
    scope(patient_id,user)
    query={'patient_id':patient_id}
    if status!='all':query['status']=status
    return [view(r) for r in db.monitoring_configurations.find(query,{'history':0}).sort('configuration_id',1).skip(offset).limit(limit)]

@router.get('/{configuration_id}')
def read_monitoring_configuration(patient_id:str,configuration_id:str,user=Depends(get_current_user)):
    scope(patient_id,user)
    return view(get(patient_id,configuration_id))

@router.get('/{configuration_id}/history')
def monitoring_configuration_history(patient_id:str,configuration_id:str,offset:int=Query(default=0,ge=0),
    limit:int=Query(default=50,ge=1,le=200),user=Depends(get_current_user)):
    scope(patient_id,user)
    row=get(patient_id,configuration_id)
    return serialize_document([{k:v for k,v in e.items() if k not in {'command_key','fingerprint'}} for e in row['history'][offset:offset+limit]])

def change(patient,config_id,payload,key,user,action):
    scope(patient,user,True)
    row=get(patient,config_id)
    token,fingerprint=command(user,key,payload,action)
    duplicate=replay(row,token,fingerprint)
    if duplicate:return duplicate
    if payload.expected_version!=row['version']:
        raise HTTPException(409,'Configuration changed; refresh before updating')
    if action=='update':
        validate_parameter(row['parameter_id'],row['context'],payload.configuration)
        fields={'configuration':payload.configuration.model_dump(mode='json')}
    else:fields={'status':'active' if action=='activate' else 'inactive'}
    if all(row[k]==v for k,v in fields.items()):
        raise HTTPException(422,'No configuration change supplied')
    now=datetime.now(timezone.utc)
    fields.update(version=row['version']+1,updated_at=now,updated_by=user['username'])
    candidate={**row,**fields}
    entry=event(candidate,user,token,fingerprint,action,now)
    candidate['history']=[*row['history'],entry]
    budget=MAX_BYTES if action=='deactivate' else MAX_BYTES-DEACTIVATION_RESERVE
    if len(BSON.encode(candidate))>budget:
        raise HTTPException(409,'Configuration storage limit reached; history retained')
    changed=db.monitoring_configurations.find_one_and_update(
        {'patient_id':patient,'configuration_id':config_id,'version':payload.expected_version},
        {'$set':fields,'$push':{'history':entry}},return_document=ReturnDocument.AFTER)
    if changed is None:
        duplicate=replay(get(patient,config_id),token,fingerprint)
        if duplicate:return duplicate
        raise HTTPException(409,'Configuration changed; refresh before updating')
    return view(changed)

@router.put('/{configuration_id}')
def update_monitoring_configuration(patient_id:str,configuration_id:str,payload:MonitoringUpdate,
    idempotency_key:str=Header(min_length=8,max_length=128,pattern=r'^[A-Za-z0-9_-]+$'),user=Depends(get_current_user)):
    return change(patient_id,configuration_id,payload,idempotency_key,user,'update')

@router.post('/{configuration_id}/activate')
def activate_monitoring_configuration(patient_id:str,configuration_id:str,payload:MonitoringStatus,
    idempotency_key:str=Header(min_length=8,max_length=128,pattern=r'^[A-Za-z0-9_-]+$'),user=Depends(get_current_user)):
    return change(patient_id,configuration_id,payload,idempotency_key,user,'activate')

@router.post('/{configuration_id}/deactivate')
def deactivate_monitoring_configuration(patient_id:str,configuration_id:str,payload:MonitoringStatus,
    idempotency_key:str=Header(min_length=8,max_length=128,pattern=r'^[A-Za-z0-9_-]+$'),user=Depends(get_current_user)):
    return change(patient_id,configuration_id,payload,idempotency_key,user,'deactivate')
