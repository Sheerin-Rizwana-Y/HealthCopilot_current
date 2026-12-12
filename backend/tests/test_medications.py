"""PR17: synthetic MongoDB, real session/role checks, deterministic clock."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone, timedelta
import uuid
import pytest
from test_profiles import accounts, login, ROLES
from app import medications as meds, medication_schedule as scheduling
from app.medication_schemas import MedicationFields, Schedule
from app.migrate_medications import migrate

BASE='/api/v1/patients/SYN-A'
ROOT=BASE+'/medication-records'
NOW=datetime(2026,12,12,7,tzinfo=timezone.utc)

@pytest.fixture
def system(accounts,monkeypatch):
    api,db=accounts
    monkeypatch.setattr(meds,'db',db)
    monkeypatch.setattr(meds,'utcnow',lambda: NOW)
    migrate(db,True)
    return api,db,{r:login(api,r) for r in ROLES}

def headers(auth,key=None): return {**auth,'Idempotency-Key':key or uuid.uuid4().hex}

def fields(**extra):
    return {'name':'Synthetic free text medication','form':'liquid','strength':5,'strength_unit':'mg/mL',
        'dose':2.5,'dose_unit':'mL','route':'oral','schedule':{'kind':'daily','timezone':'UTC','times':['08:00']},
        'start_date':'2026-12-08',**extra}

def create(system,role='doctor',key=None,**extra):
    api,db,auth=system
    body=fields(**extra)
    if role=='doctor': body['prescription_source']='Synthetic clinic prescription'
    r=api.post(ROOT+('/prescriptions' if role=='doctor' else '/personal'),headers=headers(auth[role],key),json=body)
    assert r.status_code==201,r.text
    return r.json()

def path(row): return ROOT+'/'+row['medication_id']

def occurrences(system,row,start='2026-12-08',end='2026-12-11'):
    api,db,auth=system
    r=api.get(path(row)+'/occurrences',headers=auth['caregiver'],params={'start':start,'end':end})
    assert r.status_code==200,r.text
    return r.json()['items']

def report(system,row,item,status='missed',key=None,**extra):
    api,db,auth=system
    body={k:item[k] for k in ['medication_version','occurrence_id','scheduled_at']}
    body.update(status=status,**extra)
    return api.post(path(row)+'/adherence',headers=headers(auth['caregiver'],key),json=body)

def summary(system,row):
    api,db,auth=system
    r=api.get(path(row)+'/summary',headers=auth['doctor'])
    assert r.status_code==200,r.text
    return r.json()

def correct(system,row,item,status='taken',version=1,**extra):
    api,db,auth=system
    return api.post(path(row)+'/adherence/'+item['occurrence_id']+'/corrections',headers=headers(auth['caregiver']),
        json={'expected_version':version,'status':status,'reason':'Corrected synthetic report',**extra})

@pytest.mark.parametrize('role',ROLES)
def test_role_matrix_and_cross_patient(system,role):
    api,db,auth=system
    row=create(system)
    personal=create(system,'patient')
    for url in [ROOT,path(row),path(row)+'/history',path(row)+'/summary',BASE+'/medication-eligibility']:
        assert api.get(url,headers=auth[role]).status_code==(200 if role in ROLES[:4] else 403)
        assert api.get(url.replace('SYN-A','SYN-FOREIGN'),headers=auth[role]).status_code==403
    for suffix,allowed in [('personal',['patient','family_member']),('prescriptions',['doctor'])]:
        body=fields()
        if suffix=='prescriptions': body['prescription_source']='Synthetic clinic'
        assert api.post(ROOT+'/'+suffix,headers=headers(auth[role]),json=body).status_code==(201 if role in allowed else 403)
    body={'expected_version':1,'medication':fields(dose=3),'reason':'Dose review'}
    assert api.post(path(row)+'/updates',headers=headers(auth[role]),json=body).status_code==(200 if role=='doctor' else 403)
    assert api.post(path(personal)+'/updates',headers=headers(auth[role]),json=body).status_code==(200 if role in ['patient','family_member'] else 403)
    item=occurrences(system,row)[0]
    body={k:item[k] for k in ['medication_version','occurrence_id','scheduled_at']};body['status']='missed'
    r=api.post(path(row)+'/adherence',headers=headers(auth[role]),json=body)
    assert r.status_code==(201 if role=='caregiver' else 403),r.text
    if role!='caregiver': assert api.post(path(row)+'/adherence/'+item['occurrence_id']+'/corrections',headers=headers(auth[role]),json={'expected_version':1,'status':'missed','reason':'No'}).status_code==403

def test_sources_condition_isolation_and_legacy(system):
    api,db,auth=system
    row=create(system,'family_member')
    assert row['category']=='self_reported' and row['reporter_role']=='family_member' and row['prescribing_doctor'] is None
    db.medical_conditions.insert_one({'patient_id':'SYN-FOREIGN','condition_id':'foreign'})
    assert api.post(ROOT+'/personal',headers=headers(auth['patient']),json=fields(condition_id='foreign')).status_code==422
    db.medical_conditions.insert_one({'patient_id':'SYN-A','condition_id':'self-condition','verification_status':'pending_review'})
    linked=create(system,'patient',condition_id='self-condition')
    assert linked['verification_status']=='non_doctor_verified'
    assert db.medical_conditions.find_one({'condition_id':'self-condition'})['verification_status']=='pending_review'
    old=api.post(BASE+'/medications',headers=auth['doctor'],json={'name':'Legacy'}).json()
    assert old['verification_status']=='unverified'
    legacy_id=db.medications.insert_one({'patient_id':'SYN-A','name':'Historical','verification_status':'doctor_confirmed'}).inserted_id
    rows=api.get(BASE+'/medications',headers=auth['patient']).json()
    assert next(x for x in rows if x.get('id')==str(legacy_id))['category']=='legacy_unverified'
    assert 'commands' not in str(rows) and 'fingerprint' not in str(rows) and 'adherence' not in row
    assert api.post(BASE+'/medications/'+row['medication_id']+'/events',headers=auth['caregiver'],json={'event':'dose_marked_taken'}).status_code==409
    assert db.medications.find_one({'_id':legacy_id})['verification_status']=='doctor_confirmed'

@pytest.mark.parametrize('bad',[
    {'dose':True},{'dose':0},{'strength_unit':None},{'dose_unit':' '},{'name':' '},{'end_date':'2026-12-07'},
    {'schedule':{'kind':'daily','timezone':'Unknown/Nowhere','times':['08:00']}},
    {'schedule':{'kind':'daily','timezone':'UTC','times':['25:00']}},
    {'schedule':{'kind':'daily','timezone':'UTC','times':['08:00','08:00']}},
    {'schedule':{'kind':'daily','timezone':'UTC','times':[]}},
    {'schedule':{'kind':'weekly','timezone':'UTC','times':['08:00'],'weekdays':[1,3]}},
    {'schedule':{'kind':'interval','timezone':'UTC','times':['08:00']}},
    {'schedule':{'kind':'as_needed','timezone':'UTC','times':['08:00']}},
    {'schedule':{'kind':'weekdays','timezone':'UTC','times':['08:00'],'weekdays':[True]}},
])
def test_validation(bad):
    with pytest.raises(ValueError): MedicationFields(**fields(**bad))

def test_multiple_doses_partial_unknown_and_fourth_day(system):
    row=create(system,schedule={'kind':'daily','timezone':'UTC','times':['08:00','18:00']})
    items=occurrences(system,row)
    assert len(items)==8 and len({x['occurrence_id'] for x in items})==8
    assert summary(system,row)['counts_due_scheduled']['not_recorded']==8
    for item in items[:6]: assert report(system,row,item).status_code==201
    s=summary(system,row)
    # Last completed scheduled day is unknown, so cannot bridge the prior 3 days.
    assert s['confirmed_missed_scheduled_days']==0 and not s['notification_eligible']
    assert s['historical_streaks'][0]['scheduled_days']==3
    assert report(system,row,items[6]).status_code==201
    assert not summary(system,row)['notification_eligible']
    assert report(system,row,items[7]).status_code==201
    s=summary(system,row)
    assert s['confirmed_missed_scheduled_days']==4 and s['notification_eligible']
    identity=s['eligibility_event_id']
    assert summary(system,row)['eligibility_event_id']==identity
    r=correct(system,row,items[4],actual_at=items[4]['scheduled_at'])
    assert r.status_code==200,r.text
    s=summary(system,row)
    assert s['confirmed_missed_scheduled_days']==1 and not s['notification_eligible']
    assert s['counts_due_scheduled']['taken']==1
    history=system[0].get(path(row)+'/adherence/'+items[4]['occurrence_id']+'/history',headers=system[2]['doctor']).json()
    assert len(history)==2 and history[0]['snapshot']['status']=='missed' and history[1]['snapshot']['status']=='taken'

@pytest.mark.parametrize('status',['taken','skipped','refused','unknown'])
def test_non_missed_day_breaks_streak(system,status):
    row=create(system)
    items=occurrences(system,row)
    for i,item in enumerate(items):
        if i==2:
            if status=='unknown': continue
            kwargs={'actual_at':item['scheduled_at']} if status=='taken' else {'reason':'Synthetic choice'}
            assert report(system,row,item,status,**kwargs).status_code==201
        else: assert report(system,row,item).status_code==201
    s=summary(system,row)
    assert not s['notification_eligible'] and s['confirmed_missed_scheduled_days']==1


def test_exact_threshold_and_continuous_identity(system,monkeypatch):
    row=create(system)
    items=occurrences(system,row)
    monkeypatch.setattr(meds,'utcnow',lambda:datetime(2026,12,11,7,tzinfo=timezone.utc))
    for item in items[:3]: assert report(system,row,item).status_code==201
    assert summary(system,row)['confirmed_missed_scheduled_days']==3
    assert not summary(system,row)['notification_eligible']
    monkeypatch.setattr(meds,'utcnow',lambda:NOW)
    assert report(system,row,items[3]).status_code==201
    old=summary(system,row)['eligibility_event_id']
    monkeypatch.setattr(meds,'utcnow',lambda:NOW+timedelta(days=1))
    item=occurrences(system,row,'2026-12-12','2026-12-12')[0]
    assert report(system,row,item).status_code==201
    assert summary(system,row)['eligibility_event_id']==old
    assert system[1].alerts.count_documents({})==0

@pytest.mark.parametrize('sched,days',[
    ({'kind':'weekly','timezone':'UTC','times':['08:00'],'weekdays':[1]},['2026-12-08','2026-12-15','2026-12-22','2026-12-29']),
    ({'kind':'weekdays','timezone':'UTC','times':['08:00'],'weekdays':[1,3]},['2026-12-08','2026-12-10','2026-12-15','2026-12-17']),
    ({'kind':'interval','timezone':'UTC','times':['08:00'],'interval_days':2},['2026-12-08','2026-12-10','2026-12-12','2026-12-14']),
])
def test_irregular_scheduled_streaks_not_daily_alert(system,monkeypatch,sched,days):
    row=create(system,schedule=sched,end_date=days[-1])
    monkeypatch.setattr(meds,'utcnow',lambda:datetime.fromisoformat(days[-1]+'T09:00:00+00:00'))
    items=occurrences(system,row,days[0],days[-1])
    assert [x['local_date'] for x in items]==days
    for item in items: assert report(system,row,item).status_code==201
    s=summary(system,row)
    assert s['confirmed_missed_scheduled_days']==4 and not s['notification_eligible']


def test_as_needed_has_no_obligations_and_actual_report(system):
    api,db,auth=system
    row=create(system,schedule={'kind':'as_needed','timezone':'Asia/Kolkata'})
    assert occurrences(system,row)==[]
    s=summary(system,row)
    assert sum(s['counts_due_scheduled'].values())==0 and s['reporting_completeness'] is None and not s['notification_eligible']
    at=NOW-timedelta(hours=1)
    body={'medication_version':1,'occurrence_id':scheduling.identity(row['medication_id'],1,at,True),'actual_at':at.isoformat(),'status':'taken'}
    r=api.post(path(row)+'/adherence',headers=headers(auth['caregiver']),json=body)
    assert r.status_code==201,r.text
    assert summary(system,row)['last_recorded_administration']==at.isoformat()


def test_future_end_discontinue_and_late_historical_reporting(system,monkeypatch):
    api,db,auth=system
    future=create(system,start_date='2026-12-20')
    assert future['applicability']=='upcoming' and occurrences(system,future)==[]
    row=create(system,end_date='2026-12-10')
    assert row['applicability']=='completed' and len(occurrences(system,row))==3
    r=api.post(path(row)+'/updates',headers=headers(auth['doctor']),json={'expected_version':1,'reason':'Extend','medication':fields(end_date=None)})
    assert r.status_code==409
    row=create(system)
    items=occurrences(system,row)
    r=api.post(path(row)+'/updates',headers=headers(auth['doctor']),json={'expected_version':1,'reason':'Prospective dose change','medication':fields(dose=4,schedule={'kind':'daily','timezone':'UTC','times':['09:00']})})
    assert r.status_code==200,r.text
    now_items=occurrences(system,row,'2026-12-08','2026-12-13')
    assert [x['medication_version'] for x in now_items]==[1,1,1,1,2,2]
    assert now_items[0]['medication_snapshot']['dose']==2.5 and now_items[-1]['medication_snapshot']['dose']==4
    assert report(system,row,items[0],'taken',actual_at=items[0]['scheduled_at']).status_code==201
    r=api.post(path(row)+'/lifecycle',headers=headers(auth['doctor']),json={'expected_version':2,'status':'discontinued','reason':'Stopped by doctor'})
    assert r.status_code==200,r.text
    assert len(occurrences(system,row,'2026-12-08','2026-12-20'))==4
    assert report(system,row,items[1]).status_code==201
    assert not summary(system,row)['notification_eligible']
    assert len(api.get(path(row)+'/history',headers=auth['patient']).json())==3


def test_invalid_occurrences_and_actual_timestamps(system):
    api,db,auth=system
    row=create(system)
    item=occurrences(system,row)[0]
    assert report(system,row,item,'taken',actual_at=(NOW+timedelta(hours=1)).isoformat()).status_code==422
    assert report(system,row,item,'taken',actual_at='2026-12-08T08:00:00').status_code==422
    assert report(system,row,item,'taken',actual_at='2026-12-07T08:00:00Z').status_code==422
    assert report(system,row,item,medication_version=99).status_code==422
    assert report(system,row,item,occurrence_id='a'*64).status_code==422
    assert report(system,row,item,scheduled_at='2026-12-08T09:00:00Z').status_code==422
    upcoming=occurrences(system,row,'2026-12-12','2026-12-12')[0]
    assert report(system,row,upcoming).status_code==422
    other=create(system)
    assert report(system,other,item).status_code==422
    assert report(system,row,item,'skipped').status_code==422


def test_idempotency_concurrent_reports_and_corrections(system):
    api,db,auth=system
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows=list(pool.map(lambda _: create(system,key='same-create-key'),range(4)))
    assert len({r['medication_id'] for r in rows})==1
    row=rows[0]
    assert db.medications.count_documents({'schema_version':2})==1
    bad=fields(dose=8,prescription_source='Synthetic clinic prescription')
    assert api.post(ROOT+'/prescriptions',headers=headers(auth['doctor'],'same-create-key'),json=bad).status_code==409
    item=occurrences(system,row)[0]
    with ThreadPoolExecutor(max_workers=4) as pool:
        replies=list(pool.map(lambda _:report(system,row,item,key='same-report-key'),range(4)))
    assert [r.status_code for r in replies]==[201]*4
    assert report(system,row,item,key='same-report-key',notes='changed').status_code==409
    assert report(system,row,item).status_code==409
    item2=occurrences(system,row)[1]
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies=list(pool.map(lambda _:report(system,row,item2),range(2)))
    assert sorted(r.status_code for r in replies)==[201,409]
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies=list(pool.map(lambda _:correct(system,row,item,'refused'),range(2)))
    assert sorted(r.status_code for r in replies)==[200,409]
    stored=db.medications.find_one({'_id':row['medication_id']})
    assert len(stored['adherence'])==2 and len(stored['adherence'][item['occurrence_id']]['history'])==2


def test_medication_update_concurrency_and_replay(system):
    api,db,auth=system
    row=create(system)
    body={'expected_version':1,'reason':'Change','medication':fields(dose=9)}
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies=list(pool.map(lambda _:api.post(path(row)+'/updates',headers=headers(auth['doctor']),json=body),range(2)))
    assert sorted(r.status_code for r in replies)==[200,409]
    body={'expected_version':2,'status':'completed','reason':'Course completed'}
    h=headers(auth['doctor'],'lifecycle-replay-key')
    assert api.post(path(row)+'/lifecycle',headers=h,json=body).status_code==200
    assert api.post(path(row)+'/lifecycle',headers=h,json=body).status_code==200
    assert api.post(path(row)+'/lifecycle',headers=h,json={**body,'reason':'Changed'}).status_code==409


@pytest.mark.parametrize('change',['association','account','session','ownership'])
def test_revocation_applies_to_retries(system,change):
    api,db,auth=system
    row=create(system,'patient',key='retry-personal-key')
    if change=='association': db.users.update_one({'role':'patient'},{'$set':{'patient_ids':[]}})
    if change=='account': db.users.update_one({'role':'patient'},{'$set':{'is_active':False}})
    if change=='session': db.users.update_one({'role':'patient'},{'$set':{'token_version':1}})
    if change=='ownership': db.patients.update_one({'patient_id':'SYN-A'},{'$set':{'owner_username':'foreign@example.invalid'}})
    assert api.post(ROOT+'/personal',headers=headers(auth['patient'],'retry-personal-key'),json=fields()).status_code in [401,403]
    assert api.get(path(row),headers=auth['patient']).status_code in [401,403]


def test_timezone_dst_pagination_capacity_and_empty(system,monkeypatch):
    api,db,auth=system
    assert api.get(ROOT,headers=auth['patient']).json()==[]
    row=create(system,schedule={'kind':'daily','timezone':'Asia/Kolkata','times':['00:30','08:00']})
    items=occurrences(system,row)
    assert items[0]['scheduled_at']=='2026-12-07T19:00:00+00:00' and items[0]['local_date']=='2026-12-08'
    r=api.get(path(row)+'/occurrences',headers=auth['patient'],params={'start':'2026-12-08','end':'2026-12-11','limit':2,'offset':1}).json()
    assert r['total']==8 and len(r['items'])==2
    assert api.get(path(row)+'/occurrences',headers=auth['patient'],params={'start':'2020-01-01','end':'2026-12-11'}).status_code==422
    from zoneinfo import ZoneInfo
    from datetime import date
    zone=ZoneInfo('America/New_York')
    assert scheduling.local_instant(date(2026,3,8),'02:30',zone).isoformat()=='2026-03-08T07:30:00+00:00'
    assert scheduling.local_instant(date(2026,11,1),'01:30',zone).isoformat()=='2026-11-01T05:30:00+00:00'
    monkeypatch.setattr(meds,'MAX_BYTES',100)
    assert report(system,row,items[0]).status_code==409
    assert db.medications.find_one({'_id':row['medication_id']})['adherence']=={}
    assert migrate()==['medications_patient_schema']

def test_report_at_change_boundary_is_preserved(system,monkeypatch):
    api,db,auth=system
    row=create(system)
    boundary=datetime(2026,12,12,8,tzinfo=timezone.utc)
    monkeypatch.setattr(meds,'utcnow',lambda:boundary)
    item=occurrences(system,row,'2026-12-12','2026-12-12')[0]
    assert report(system,row,item).status_code==201
    body={'expected_version':1,'reason':'Prospective','medication':fields(dose=4)}
    assert api.post(path(row)+'/updates',headers=headers(auth['doctor']),json=body).status_code==200
    after=occurrences(system,row,'2026-12-12','2026-12-12')
    assert len(after)==1 and after[0]['occurrence_id']==item['occurrence_id'] and after[0]['status']=='missed'


def test_schedule_change_suppresses_daily_policy_and_closure_actual_time(system,monkeypatch):
    api,db,auth=system
    row=create(system)
    items=occurrences(system,row)
    for item in items: assert report(system,row,item).status_code==201
    assert summary(system,row)['notification_eligible']
    body={'expected_version':1,'reason':'Weekly now','medication':fields(schedule={'kind':'weekly','timezone':'UTC','times':['08:00'],'weekdays':[1]})}
    assert api.post(path(row)+'/updates',headers=headers(auth['doctor']),json=body).status_code==200
    assert not summary(system,row)['notification_eligible']
    assert api.post(path(row)+'/lifecycle',headers=headers(auth['doctor']),json={'expected_version':2,'status':'discontinued','reason':'Stop'}).status_code==200
    monkeypatch.setattr(meds,'utcnow',lambda:NOW+timedelta(days=1))
    assert correct(system,row,items[0],actual_at=(NOW+timedelta(hours=1)).isoformat()).status_code==422
    assert correct(system,row,items[0],actual_at=items[0]['scheduled_at']).status_code==200


def test_large_summary_fails_instead_of_truncation_and_no_cross_medication_streak(system):
    api,db,auth=system
    old=create(system,start_date='2000-01-01')
    assert api.get(path(old)+'/summary',headers=auth['doctor']).status_code==422
    a=create(system)
    b=create(system)
    for item in occurrences(system,a): assert report(system,a,item).status_code==201
    assert summary(system,a)['notification_eligible'] and not summary(system,b)['notification_eligible']
    assert summary(system,b)['counts_due_scheduled']['not_recorded']==4


def test_history_pagination_and_revoked_caregiver_retry(system):
    api,db,auth=system
    row=create(system)
    items=occurrences(system,row)
    assert report(system,row,items[0],key='caregiver-retry').status_code==201
    r=api.get(path(row)+'/adherence',headers=auth['family_member'],params={'start':'2026-12-08','end':'2026-12-11','limit':1}).json()
    assert r['total']==1 and r['items'][0]['recording_caregiver']=='caregiver@example.invalid'
    assert r['items'][0]['recorded_at']!=r['items'][0]['scheduled_at']
    assert correct(system,row,items[0],'skipped',reason=' ').status_code==422
    db.users.update_one({'role':'caregiver'},{'$set':{'patient_ids':[]}})
    assert report(system,row,items[0],key='caregiver-retry').status_code==403
    assert correct(system,row,items[0],'refused').status_code==403

@pytest.mark.parametrize('outcome',['taken','refused','skipped'])
def test_non_missed_report_interrupts_before_last_dose_due(system,monkeypatch,outcome):
    row=create(system,schedule={'kind':'daily','timezone':'UTC','times':['08:00','18:00']})
    for item in occurrences(system,row): assert report(system,row,item).status_code==201
    assert summary(system,row)['notification_eligible']
    monkeypatch.setattr(meds,'utcnow',lambda:datetime(2026,12,12,9,tzinfo=timezone.utc))
    today=occurrences(system,row,'2026-12-12','2026-12-12')
    extra={'actual_at':today[0]['scheduled_at']} if outcome=='taken' else {'reason':'Synthetic choice'}
    assert report(system,row,today[0],outcome,**extra).status_code==201
    s=summary(system,row)
    assert not s['notification_eligible'] and s['confirmed_missed_scheduled_days']==0
    assert s['counts_recorded_all'][outcome]==1

@pytest.mark.parametrize('limit_kind',['days','occurrences'])
def test_eligibility_isolates_oversized_records_and_paginates(system,monkeypatch,limit_kind):
    api,db,auth=system
    if limit_kind=='days':
        oversized=create(system,start_date='2000-01-01')
    else:
        oversized=create(system,schedule={'kind':'daily','timezone':'UTC','times':['08:00','18:00']})
        monkeypatch.setattr(scheduling,'MAX_OCCURRENCES',5)
    eligible=create(system)
    for item in occurrences(system,eligible): assert report(system,eligible,item).status_code==201
    response=api.get(BASE+'/medication-eligibility',headers=auth['doctor'])
    assert response.status_code==200,response.text
    page=response.json()
    assert not page['complete'] and page['total']==2 and page['next_offset'] is None
    assert len(page['errors'])==1 and page['errors'][0]['medication_id']==oversized['medication_id']
    assert page['errors'][0]['notification_eligible'] is None
    assert page['errors'][0]['code']=='summary_limit_exceeded'
    assert len(page['items'])==1 and page['items'][0]['medication_id']==eligible['medication_id']
    assert page['items'][0]['notification_eligible']
    assert api.get(path(oversized)+'/summary',headers=auth['doctor']).status_code==422
    seen=[]
    offset=0
    while offset is not None:
        page=api.get(BASE+'/medication-eligibility',headers=auth['doctor'],params={'offset':offset,'limit':1}).json()
        seen.extend(x['medication_id'] for x in page['items']+page['errors'])
        offset=page['next_offset']
    assert sorted(seen)==sorted([oversized['medication_id'],eligible['medication_id']])
    assert api.get(BASE.replace('SYN-A','SYN-FOREIGN')+'/medication-eligibility',headers=auth['doctor']).status_code==403


def test_eligibility_does_not_hide_unexpected_errors(system,monkeypatch):
    from fastapi import HTTPException
    api,db,auth=system
    create(system)
    def fail(*args): raise HTTPException(503,'Summary unavailable')
    monkeypatch.setattr(scheduling,'summarize',fail)
    assert api.get(BASE+'/medication-eligibility',headers=auth['doctor']).status_code==503


def test_structured_readers_and_box_events_do_not_leak_or_record_adherence(system,monkeypatch):
    from app import main
    api,db,auth=system
    row=create(system)
    item=occurrences(system,row)[0]
    assert report(system,row,item).status_code==201
    before=db.medications.find_one({'_id':row['medication_id']})
    forbidden={'commands','fingerprint','command_key','revision','_id','history','adherence'}
    def safe(value):
        if isinstance(value,dict):
            assert not forbidden.intersection(value)
            for v in value.values(): safe(v)
        elif isinstance(value,list):
            for v in value:safe(v)
    for url in [BASE+'/medications',ROOT,path(row)]:
        response=api.get(url,headers=auth['caregiver'])
        assert response.status_code==200
        safe(response.json())
    for event in ['box_opened','dose_marked_taken','dose_missed','refill']:
        assert api.post(BASE+'/medications/'+row['medication_id']+'/events',headers=auth['caregiver'],json={'event':event}).status_code==409
    monkeypatch.setattr(main,'on_reading',lambda *args:None)
    main.store_vital('SYN-A',{'medicine_box_open':True,'recorded_at':NOW},source_override='esp32')
    events=api.get(BASE+'/medication-events',headers=auth['caregiver']).json()
    assert any(e['event']=='box_opened' for e in events)
    safe(events)
    after=db.medications.find_one({'_id':row['medication_id']})
    assert after==before
