"""Authoritative source adapters. No new clinical thresholds or source mutations."""
from datetime import timedelta
from fastapi import HTTPException
from . import health_alert_store as store, medication_schedule as medication, measurement_schedule as measurement

MAX_PERIODS=200

def measurement_state(db,row,period,now):
    segment=measurement.applicable(row,store.aware(period['start']))
    if segment is None or segment['snapshot']['status']!='active': return 'invalidated',None
    snap=segment['snapshot']
    if snap['configuration']['category']!='periodic_measurement' or measurement.interval(snap) is None: return 'invalidated',None
    actual=measurement.period(segment,store.aware(period['start']))
    if actual['period_id']!=period['period_id'] or snap['version']!=period['configuration_version']: return 'invalidated',None
    found=db.periodic_measurements.find_one({'patient_id':row['patient_id'],'configuration_id':row['configuration_id'],
        'configuration_version':period['configuration_version'],'period.period_id':period['period_id']},{'measurement_id':1})
    if found: return 'resolved',found['measurement_id']
    if segment['end'] and segment['end']<store.aware(period['end']): return 'invalidated',None
    if row['status']=='inactive' and store.aware(period['end'])>now: return 'invalidated',None
    return ('measurement_overdue' if store.aware(period['end'])<=now else 'measurement_due'),None

def measurement_candidates(db,row,now,floor):
    candidates=[];incomplete=False
    if row['status']=='inactive': return [],False
    for segment in reversed(measurement.segments(row)):
        snap=segment['snapshot']
        if snap['status']!='active' or snap['configuration']['category']!='periodic_measurement' or measurement.interval(snap) is None: continue
        if segment['start']>now: continue
        end=min(now,segment['end']-timedelta(microseconds=1) if segment['end'] else now)
        if end<segment['start']:continue
        idx=measurement.period_index(snap,end)
        while True:
            point=max(measurement.boundary(snap,idx),segment['start'])
            period=measurement.period(segment,point)
            if period['end']<=segment['start']:break
            if period['end']<=floor:
                incomplete=True;break
            if len(candidates)>=MAX_PERIODS:
                return candidates,True
            state,found=measurement_state(db,row,period,now)
            if state in {'measurement_due','measurement_overdue'}:
                candidates.append((period,state))
            else:
                # Completed/invalid periods still consume traversal budget.
                candidates.append((period,state))
            if measurement.boundary(snap,idx)<=segment['start']:break
            idx-=1
    return candidates,incomplete

def fresh(db,event,now):
    ref=event['source_reference'];patient=event['patient_id']
    if ref['kind']=='medication':
        row=db.medications.find_one({'patient_id':patient,'medication_id':ref['id'],'schema_version':2})
        if row is None:return {'status':'invalidated','reason':'source_unavailable'}
        result=medication.summarize(row,now)
        valid=result['notification_eligible'] and result['eligibility_event_id']==event['source_event_id']
        return {'status':'open' if valid else 'invalidated','reason':'eligibility_current' if valid else 'eligibility_changed',
            'source_version':row['version'],'source_reference':{**ref,'streak_start_date':result['streak_start_date'],
                'latest_confirmed_missed_day':result['latest_confirmed_missed_day'],
                'confirmed_missed_day_streak':result['confirmed_missed_scheduled_days'],'policy':result['policy']} if valid else ref}
    if ref['kind']=='measurement_period':
        row=db.monitoring_configurations.find_one({'patient_id':patient,'configuration_id':ref['id']})
        if row is None:return {'status':'invalidated','reason':'source_unavailable'}
        state,found=measurement_state(db,row,ref['period'],now)
        if state in {'resolved','invalidated'}:
            return {'status':state,'reason':'measurement_recorded' if found else 'period_no_longer_applicable',
                'source_reference':{**ref,'measurement_id':found}}
        return {'status':'open','category':state,'reason':'period_incomplete','severity':'reminder'}
    raise HTTPException(422,'Unsupported routine alert source')
