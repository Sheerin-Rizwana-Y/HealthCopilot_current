"""Append-only periodic measurements pinned to PR14 configuration snapshots."""
import hashlib
import json
import math
from datetime import datetime,timezone
from fastapi import APIRouter,Depends,Header,HTTPException,Query
from pymongo.errors import DuplicateKeyError
from .database import db
from .dependencies import get_current_user,require_permission,require_patient_access
from .serialization import serialize_document
from .measurement_schemas import PeriodicMeasurementCreate
from . import measurement_schedule as schedule

router=APIRouter(prefix='/api/v1/patients/{patient_id}',tags=['Periodic measurements'])

def utcnow():return datetime.now(timezone.utc)

def scope(patient,user,write=False):
    require_permission(user,'measurements.write' if write else 'medical.read')
    require_patient_access(patient,user)

def public(row):
    return serialize_document({k:v for k,v in row.items() if k not in {'_id','fingerprint'}})

def configuration(patient,identity):
    row=db.monitoring_configurations.find_one({'patient_id':patient,'configuration_id':identity})
    if row is None:raise HTTPException(404,'Configuration not found')
    return row

def compare(value,bounds):
    if not bounds:return 'no_configured_range'
    if bounds.get('lower') is not None and value<bounds['lower']:return 'below_configured_range'
    if bounds.get('upper') is not None and value>bounds['upper']:return 'above_configured_range'
    return 'within_configured_range'

def calculated_segment(row,at):
    try:return schedule.applicable(row,at)
    except (ValueError,OverflowError):raise HTTPException(422,'Configuration calendar outside supported range') from None

@router.post('/periodic-measurements',status_code=201)
def record_periodic_measurement(patient_id:str,payload:PeriodicMeasurementCreate,
    idempotency_key:str=Header(min_length=8,max_length=128,pattern=r'^[A-Za-z0-9_-]+$'),user=Depends(get_current_user)):
    scope(patient_id,user,True)
    identity=hashlib.sha256(json.dumps([patient_id,user['username'],idempotency_key]).encode()).hexdigest()
    fingerprint=hashlib.sha256(json.dumps(payload.model_dump(mode='json'),sort_keys=True).encode()).hexdigest()
    old=db.periodic_measurements.find_one({'_id':identity,'patient_id':patient_id})
    if old:
        if old['fingerprint']!=fingerprint:raise HTTPException(409,'Idempotency key already used for a different request')
        return public(old)
    now=utcnow()
    if payload.measured_at>now:raise HTTPException(422,'Measurement time cannot be in the future')
    config=configuration(patient_id,payload.configuration_id)
    segment=calculated_segment(config,payload.measured_at)
    if segment is None or segment['snapshot']['status']!='active':raise HTTPException(409,'No active configuration at measurement time')
    snapshot=segment['snapshot'];details=snapshot['configuration']
    if snapshot['version']!=payload.configuration_version:raise HTTPException(409,'Select the configuration version applicable at measurement time')
    if details['category']!='periodic_measurement':raise HTTPException(422,'Use existing sensor ingestion for continuous monitoring')
    if details['source']!=payload.source:raise HTTPException(422,'Source must match configuration')
    components={c['identifier']:c for c in details['components']}
    if set(payload.values)!=set(components):raise HTTPException(422,'Values must match configured components exactly')
    if any(v.unit!=components[k]['unit'] for k,v in payload.values.items()):raise HTTPException(422,'Units must match configuration')
    try:period=schedule.period(segment,payload.measured_at)
    except (ValueError,OverflowError):raise HTTPException(422,'Configuration calendar outside supported range') from None
    row={'_id':identity,'measurement_id':identity,'patient_id':patient_id,
        'configuration_id':payload.configuration_id,'configuration_version':snapshot['version'],
        'configuration_snapshot':snapshot,'parameter_id':snapshot['parameter_id'],'context':snapshot['context'],
        'values':payload.model_dump(mode='json')['values'],'measured_at':payload.measured_at,'entered_at':now,
        'recorded_by':user['username'],'source':payload.source,'notes':payload.notes,'period':period,
        'range_comparisons':{k:compare(v.value,components[k].get('reference_range')) for k,v in payload.values.items()},
        'fingerprint':fingerprint}
    # The immutable version read above is the submission's configuration snapshot;
    # a concurrent doctor edit cannot rewrite this record's clinical context.
    try:db.periodic_measurements.insert_one(row)
    except DuplicateKeyError:
        old=db.periodic_measurements.find_one({'_id':identity,'patient_id':patient_id})
        if old['fingerprint']!=fingerprint:raise HTTPException(409,'Idempotency key already used for a different request') from None
        return public(old)
    return public(row)

def query_for(patient,configuration_id=None,parameter_id=None,context=None,start=None,end=None):
    query={'patient_id':patient}
    for key,value in [('configuration_id',configuration_id),('parameter_id',parameter_id),('context',context)]:
        if value is not None:query[key]=value
    times={}
    for key,value in [('$gte',start),('$lt',end)]:
        if value is not None:
            if value.tzinfo is None:raise HTTPException(422,'Date filters require timezone-aware timestamps')
            times[key]=value
    if start and end and start>=end:raise HTTPException(422,'Start must precede end')
    if times:query['measured_at']=times
    return query

@router.get('/periodic-measurements')
def list_periodic_measurements(patient_id:str,configuration_id:str|None=None,parameter_id:str|None=None,context:str|None=None,
    start:datetime|None=None,end:datetime|None=None,offset:int=Query(default=0,ge=0,le=100000),
    limit:int=Query(default=50,ge=1,le=200),user=Depends(get_current_user)):
    scope(patient_id,user)
    query=query_for(patient_id,configuration_id,parameter_id,context,start,end)
    return [public(r) for r in db.periodic_measurements.find(query).sort([('measured_at',-1),('measurement_id',1)]).skip(offset).limit(limit)]

@router.get('/periodic-measurements/latest')
def latest_periodic_measurement(patient_id:str,configuration_id:str,user=Depends(get_current_user)):
    scope(patient_id,user)
    configuration(patient_id,configuration_id)
    row=db.periodic_measurements.find_one({'patient_id':patient_id,'configuration_id':configuration_id},sort=[('measured_at',-1),('measurement_id',1)])
    return public(row) if row else None

@router.get('/periodic-measurements/trends')
def periodic_measurement_trends(patient_id:str,configuration_id:str,start:datetime|None=None,end:datetime|None=None,
    user=Depends(get_current_user)):
    scope(patient_id,user)
    configuration(patient_id,configuration_id)
    query=query_for(patient_id,configuration_id,start=start,end=end)
    rows=list(db.periodic_measurements.find(query).sort([('measured_at',1),('measurement_id',1)]).limit(5001))
    if len(rows)>5000:raise HTTPException(422,'Narrow the time window to at most 5000 measurements')
    groups={}
    for r in rows:
        # Version separation also preserves range/source/structure changes.
        key=r['configuration_version']
        group=groups.setdefault(key,{'configuration_version':key,'configuration_snapshot':r['configuration_snapshot'],'components':{}})
        for component,value in r['values'].items():
            series=group['components'].setdefault(component,{'unit':value['unit'],'points':[]})
            series['points'].append({'measurement_id':r['measurement_id'],'measured_at':r['measured_at'],'value':value['value']})
    for group in groups.values():
        for series in group['components'].values():
            values=[p['value'] for p in series['points']];n=len(values)
            series.update(count=n,minimum=min(values),maximum=max(values),average=math.fsum(v/n for v in values),latest=series['points'][-1])
    return serialize_document({'summary_kind':'calculated_from_recorded_measurements','groups':list(groups.values())})

@router.get('/periodic-measurements/{measurement_id}')
def read_periodic_measurement(patient_id:str,measurement_id:str,user=Depends(get_current_user)):
    scope(patient_id,user)
    row=db.periodic_measurements.find_one({'patient_id':patient_id,'measurement_id':measurement_id})
    if row is None:raise HTTPException(404,'Measurement not found')
    return public(row)

@router.get('/monitoring-schedules/{configuration_id}')
def periodic_monitoring_schedule(patient_id:str,configuration_id:str,
    lookback_periods:int=Query(default=30,ge=1,le=200),user=Depends(get_current_user)):
    scope(patient_id,user)
    row=configuration(patient_id,configuration_id);now=utcnow()
    last=db.periodic_measurements.find_one({'patient_id':patient_id,'configuration_id':configuration_id},sort=[('measured_at',-1),('measurement_id',1)])
    result={'configuration_id':configuration_id,'timezone':'UTC','as_of':now,'last_measurement':public(last) if last else None,
        'current_period':None,'upcoming_period':None,'next_scheduled_at':None,'periods':[],'has_older_periods':False}
    # Explicit deactivation suppresses new reminders immediately, including pending edits.
    if row['status']=='inactive':return serialize_document({**result,'status':'inactive'})
    segment=calculated_segment(row,now)
    try:
        if segment is None or segment['snapshot']['status']=='inactive':
            future=next((s for s in schedule.segments(row) if s['start']>now and s['snapshot']['status']=='active'),None)
            return serialize_document({**result,'status':'upcoming','next_scheduled_at':future['start'] if future else None})
        snap=segment['snapshot']
        if snap['configuration']['category']!='periodic_measurement':raise HTTPException(422,'Continuous sensor schedules are outside this API')
        if schedule.interval(snap) is None:return serialize_document({**result,'status':'as_needed'})
        current=schedule.period(segment,now);index=schedule.period_index(snap,now)
        periods=[]
        for back in range(lookback_periods):
            point=schedule.boundary(snap,index-back)
            if point<segment['start']:
                if schedule.boundary(snap,index-back+1)>segment['start']:point=segment['start']
                else:break
            p=schedule.period(segment,point)
            found=db.periodic_measurements.find_one({'patient_id':patient_id,'configuration_id':configuration_id,'period.period_id':p['period_id']},{'_id':1})
            p['status']='completed' if found else ('overdue' if p['end']<=now else 'due')
            periods.append(p)
        result.update(current_period=periods[0],periods=periods,next_scheduled_at=current['end'],
            has_older_periods=schedule.boundary(snap,index-len(periods))>=segment['start'],
            status='completed' if periods[0]['status']=='completed' else ('overdue' if any(p['status']=='overdue' for p in periods) else 'due'))
        # Resolve the next period against any queued doctor version.
        following=calculated_segment(row,current['end'])
        if following and following['snapshot']['status']=='active' and following['snapshot']['configuration']['category']=='periodic_measurement' and schedule.interval(following['snapshot']):
            upcoming=schedule.period(following,current['end'])
            result['upcoming_period']={**upcoming,'status':'upcoming'}
            result['next_scheduled_at']=upcoming['start']
        else:
            result['next_scheduled_at']=None
        return serialize_document(result)
    except (ValueError,OverflowError):raise HTTPException(422,'Configuration calendar outside supported range') from None
