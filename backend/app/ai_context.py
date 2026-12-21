"""Read-only, bounded adapters to the existing authorized clinical services."""
from datetime import datetime,timedelta,timezone
from inspect import signature
import json
from fastapi import HTTPException
from fastapi.params import Query
from . import symptom_episodes as symptoms, pain_summaries as pain, monitoring_configurations as monitoring
from . import periodic_measurements as measurements, diagnosis_review as diagnoses, medications, health_alert_api as alerts
from .database import db
from .dependencies import require_permission
from .report_retrieval_api import recheck, retrieve_authorized
from .serialization import serialize_document

TOPICS=('profile','vitals','reports','symptoms','pain','monitoring','measurements','conditions','notes','medications','alerts')
LIMIT=6
MAX_ITEM=14000
MAX_CONTEXT=80000
LIMITATIONS=[
 'Recorded observations are not diagnoses. Only current doctor-confirmed conditions are confirmed findings.',
 'Missing, failed or incomplete evidence is unknown, never normal, improved, resolved or taken.',
 'Report top-k matches are candidates, not verified clinical relevance; scores are not clinical probabilities.',
 'Pain scores are reported observations, not continuous measurements. No interpolation.',
 'Monitoring ranges are doctor-authored metadata, not emergency thresholds. UTC measurement periods and medication-local days differ.',
 'Acknowledgement is not recovery; last evaluated routine alerts may be stale. No recipient delivery details are included.',
 'This read-only context cannot prescribe, change records, send notifications or override deterministic emergencies.'
]


def call(fn,patient,user,**kwargs):
    # Reuse route service implementations with explicit resolved defaults, never invoke HTTP internally.
    values={k:(v.default.default if isinstance(v.default,Query) else v.default)
        for k,v in signature(fn).parameters.items() if k not in ('patient_id','user') and k not in kwargs}
    return fn(patient_id=patient,user=user,**values,**kwargs)


def selected_topics(question,explicit):
    if explicit:return explicit
    terms={'reports':('report','evidence'),'pain':('pain','knee'),'symptoms':('symptom','cough','fever','cold'),
        'measurements':('blood pressure','glucose','thyroid','measurement','reading'),
        'monitoring':('overdue','due','monitoring','configured'),'conditions':('condition','diagnos','confirmed'),
        'medications':('medication','dose','adherence','medicine'),'alerts':('alert','warning'),'notes':('clinical note',)}
    chosen=[t for t,words in terms.items() if any(w in question.lower() for w in words)]
    return chosen[:4] or ['conditions','symptoms','measurements','medications']


def load_topic(topic,patient,user,question,lower,upper):
    scopes={'pain':'Observation window; current episode state is all-time','measurements':'Actual measurement window, UTC',
        'vitals':'Recorded observation window, UTC','alerts':'Alert creation window, UTC; evaluations are last stored',
        'medications':'Full-course authoritative summary; adherence history uses window calendar dates in each medication timezone'}
    extras={'time_scope':scopes.get(topic,'Current records plus explicitly bounded history; not filtered by observation window')};rows=[]
    if topic=='reports':
        result=retrieve_authorized(patient,user,question,3);result.pop('synthetic_verified',None)
        rows=result.pop('items');return rows,{**result,'coverage':'top_k_candidates_only','relevance':'not_clinically_verified'}
    if topic=='profile':
        row=db.patients.find_one({'patient_id':patient}) or {}
        rows=[{k:row.get(k) for k in ['patient_id','display_name','date_of_birth','gender','updated_at']}]
    elif topic=='vitals':
        rows=[{'record_id':str(r['_id']),**{k:r.get(k) for k in ['recorded_at','heart_rate_bpm','spo2_percent','temperature_c','fall_detected','source','signal_quality']}}
            for r in db.vitals.find({'patient_id':patient,'recorded_at':{'$gte':lower,'$lt':upper}}).sort('recorded_at',-1).limit(LIMIT+1)]
        extras['limitation']='Irregular observations, not a verified 200 Hz IMU model input.'
    elif topic=='symptoms':
        rows=call(symptoms.list_symptom_episodes,patient,user,limit=LIMIT+1)
        for row in rows[:LIMIT]:
            observations=call(symptoms.list_symptom_observations,patient,user,episode_id=row['episode_id'],limit=21)
            row['observations']=observations[:20];row['observation_coverage']='first_20' if len(observations)>20 else 'complete'
    elif topic=='pain':
        rows=call(pain.list_pain_summaries,patient,user,status='all',limit=LIMIT+1,start=lower.isoformat(),end=upper.isoformat())
    elif topic=='monitoring':
        rows=call(monitoring.list_monitoring_configurations,patient,user,status='all',limit=LIMIT+1)
        for row in rows[:LIMIT]:
            try:row['schedule']=call(measurements.periodic_monitoring_schedule,patient,user,configuration_id=row['configuration_id'],lookback_periods=7)
            except HTTPException as exc:
                if exc.status_code in (401,403):raise
                row['schedule']={'state':'unavailable','reason':'source_query_limit_or_unsupported_schedule'}
        extras['schedule_coverage']='Current applicable version, at most seven UTC periods; not all historical overdue periods.'
    elif topic=='measurements':
        rows=call(measurements.list_periodic_measurements,patient,user,start=lower,end=upper,limit=LIMIT+1)
        extras['limitation']='Actual entries only; compare only matching configuration/version/context/components/units. No automatic trend aggregation.'
    elif topic=='conditions':
        rows=call(diagnoses.list_medical_conditions,patient,user,limit=LIMIT+1)
        legacy=list(db.history.find({'patient_id':patient}).sort('created_at',-1).limit(LIMIT+1))
        extras['legacy_entries']=[{'record_id':str(r['_id']),**{k:r.get(k) for k in ['category','name','details','reported_on','created_at','created_by','source']},
            'verification_status':'legacy_unverified'} for r in legacy[:LIMIT]]
        extras['legacy_coverage']='bounded' if len(legacy)>LIMIT else 'complete'
        for row in rows[:LIMIT]:
            row['recent_decisions']=call(diagnoses.medical_condition_history,patient,user,condition_id=row['condition_id'],offset=max(0,row['version']-3),limit=3)
            row['decision_coverage']='last_three_versions' if row['version']>3 else 'complete'
    elif topic=='notes':rows=call(diagnoses.list_clinical_notes,patient,user,limit=LIMIT+1)
    elif topic=='medications':
        rows=call(medications.list_medication_records,patient,user,limit=LIMIT+1)
        for row in rows[:LIMIT]:
            try:row['adherence_summary']=call(medications.medication_summary,patient,user,medication_id=row['medication_id'])
            except HTTPException as exc:
                if exc.status_code in (401,403):raise
                row['adherence_summary']={'state':'unavailable','notification_eligible':None}
            row['adherence_history']=call(medications.medication_adherence_history,patient,user,medication_id=row['medication_id'],start=lower.date(),end=upper.date(),limit=6)
        legacy=list(db.medications.find({'patient_id':patient,'schema_version':{'$ne':2}}).limit(LIMIT+1))
        extras['legacy_entries']=[{'record_id':str(r['_id']),'name':r.get('name'),'dosage_text':r.get('dosage_text'),'schedule_text':r.get('schedule_text'),
            'category':'legacy_unverified','verification_status':'unverified'} for r in legacy[:LIMIT]]
        extras['legacy_coverage']='bounded' if len(legacy)>LIMIT else 'complete'
    elif topic=='alerts':
        result=call(alerts.unified_alerts,patient,user,start=lower,end=upper,limit=LIMIT+1)
        rows=result['items'];extras['total_in_window']=result['total']
        evaluations=call(alerts.alert_evaluation_states,patient,user,limit=LIMIT)
        extras['evaluations']=evaluations
        extras['evaluation_freshness']='Last stored evaluation only; no source evaluation or delivery is triggered.'
    if extras.get('legacy_entries'):
        rows.extend(extras.pop('legacy_entries'))
    return rows,{'state':'available' if rows else 'missing','coverage':'bounded_first_page' if len(rows)>LIMIT else 'complete_selected_scope',**extras}


def assemble(patient,user,request,*,as_of=None):
    current=recheck(patient,user);require_permission(current,'medical.read')
    upper=as_of or datetime.now(timezone.utc);lower=upper-timedelta(days=request.days)
    topics=selected_topics(request.question,request.topics)
    packet={'patient_id':patient,'as_of':upper.isoformat(),'window':{'start':lower.isoformat(),'end_exclusive':upper.isoformat()},
        'selection':topics,'sources':[],'availability':{},'limitations':LIMITATIONS}
    for topic in topics:
        try:rows,meta=load_topic(topic,patient,current,request.question,lower,upper)
        except HTTPException as exc:
            if exc.status_code in (401,403):raise
            rows=[];meta={'state':'unavailable','reason':'source_query_unavailable'}
        except Exception:
            rows=[];meta={'state':'failed','reason':'source_read_failed'}
        packet['availability'][topic]=serialize_document(meta)
        packet['availability'][topic]['selected_records']=min(len(rows),LIMIT)
        for row in rows[:LIMIT]:
            row=serialize_document(row)
            if len(json.dumps(row,ensure_ascii=False))>MAX_ITEM:
                meta=packet['availability'][topic];meta['coverage']='incomplete';meta['oversized_items']=meta.get('oversized_items',0)+1
                continue
            identity_key={'profile':'patient_id','reports':'chunk_id','symptoms':'episode_id','monitoring':'configuration_id',
                'measurements':'measurement_id','conditions':'condition_id','notes':'note_id','medications':'medication_id','alerts':'alert_id'}
            identifier=row.get('record_id') or row.get(identity_key.get(topic,''))
            if topic=='pain':identifier=row.get('episode',{}).get('episode_id')
            packet['sources'].append({'source_id':'C'+str(len(packet['sources'])+1),'module':topic,'record_id':identifier,
                'record_version':row.get('version',row.get('episode',{}).get('version')),'data':row})
    if len(json.dumps(packet,ensure_ascii=False))>MAX_CONTEXT:raise HTTPException(422,'Context capacity exceeded; select fewer topics')
    recheck(patient,user)
    return packet


def canonical(value):
    # These are moving clock-derived display fields, not record evidence or authorization.
    if isinstance(value,dict):return {k:canonical(v) for k,v in value.items() if k not in ('as_of','duration_seconds')}
    if isinstance(value,list):return [canonical(v) for v in value]
    return value


def revalidate(patient,user,request,packet):
    fresh=assemble(patient,user,request,as_of=datetime.fromisoformat(packet['as_of']))
    if canonical(fresh)!=canonical(packet):raise HTTPException(409,'Evidence changed or became unavailable; request a fresh explanation')


def evidence_state(packet):
    states=[m.get('state') for m in packet['availability'].values()]
    if not packet['sources']:
        return 'evidence_unavailable' if any(s in ('failed','unavailable','index_unavailable','retrieval_failure') for s in states) else 'no_available_evidence'
    if any(s not in ('available','success') for s in states):return 'partial_evidence'
    if any(m.get('coverage')!='complete_selected_scope' or m.get('recovered') or m.get('membership_complete') is False for m in packet['availability'].values()):return 'partial_evidence'
    # Source-specific bounds/errors remain visible in the structured packet as well.
    for source in packet['sources']:
        data=source['data']
        if data.get('schedule',{}).get('state')=='unavailable' or data.get('adherence_summary',{}).get('state')=='unavailable':return 'partial_evidence'
    return 'available_selected_scope'
