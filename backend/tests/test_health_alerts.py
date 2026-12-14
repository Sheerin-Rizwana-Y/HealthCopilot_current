"""PR18 real API and disposable MongoDB tests; all external transports are fake."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import threading
import pytest
from fastapi import HTTPException
from test_profiles import accounts, login, ROLES
from test_medications import create as medicine, occurrences, report, correct, path, headers
from test_monitoring_configurations import config
from test_periodic_measurements import reading
from app import health_alert_store as store, health_alert_evaluator as evaluator
from app import health_alert_delivery as delivery, health_alert_sources as sources
from app import medications, monitoring_configurations as monitoring, periodic_measurements as measurements
from app.config import settings
from app.migrate_medications import migrate as medication_indexes
from app.migrate_measurements import migrate as measurement_indexes

BASE='/api/v1/patients/SYN-A'
NOW=datetime(2026,12,12,7,tzinfo=timezone.utc)

@pytest.fixture
def system(accounts,monkeypatch):
    api,db=accounts
    clock=[NOW]
    for module in [store,medications,monitoring,measurements]:monkeypatch.setattr(module,'db',db)
    monkeypatch.setattr(store,'now',lambda:clock[0])
    monkeypatch.setattr(medications,'utcnow',lambda:clock[0])
    monkeypatch.setattr(measurements,'utcnow',lambda:clock[0])
    class Clock(datetime):
        @classmethod
        def now(cls,tz=None):return clock[0]
    monkeypatch.setattr(monitoring,'datetime',Clock)
    monkeypatch.setattr(settings,'routine_external_enabled',False)
    monkeypatch.setattr(settings,'routine_alert_worker_enabled',False)
    def forbidden(*args):raise AssertionError('Real external delivery forbidden')
    monkeypatch.setattr(delivery.SMTPTransport,'send',forbidden)
    medication_indexes(db,True);measurement_indexes(db.periodic_measurements,True)
    return api,db,{r:login(api,r) for r in ROLES},clock


def medsystem(system):return system[:3]

def eligible(system,days=4,**fields):
    row=medicine(medsystem(system),**fields)
    items=occurrences(medsystem(system),row)
    for item in items[:days]:assert report(medsystem(system),row,item).status_code==201
    return row,items


def plan(system,frequency='daily',effective='2026-12-10',**extra):
    api,db,auth,clock=system
    body=config(frequency=frequency if isinstance(frequency,str) else 'custom')
    body['configuration']['effective_date']=effective
    if isinstance(frequency,dict):body['configuration']['frequency']=frequency
    body['configuration'].update(extra)
    response=api.post(BASE+'/monitoring-configurations',headers=headers(auth['doctor']),json=body)
    assert response.status_code==201,response.text
    return response.json()


def events(system):return list(system[1].unified_health_alerts.find({}).sort('occurred_at',1))


def email_job(system,monkeypatch):
    api,db,auth,clock=system
    monkeypatch.setattr(settings,'routine_external_enabled',True)
    db.users.update_one({'role':'doctor'},{'$set':{'email_verified':True,'email_verified_address':'doctor@example.invalid'}})
    result=api.post('/api/v1/notification-preferences',headers=headers(auth['doctor']),json={'expected_version':0,'in_app':True,'email':True})
    assert result.status_code==200,result.text
    eligible(system);evaluator.evaluate_once()
    return db.routine_notification_jobs.find_one({'username':'doctor@example.invalid','channel':'email'})

class Fake:
    def __init__(self,outcome='accepted'):self.outcome=outcome;self.calls=[]
    def send(self,destination,key):
        self.calls.append((destination,key))
        if self.outcome=='raise':raise RuntimeError('Sensitive provider text')
        return self.outcome


@pytest.mark.parametrize('days,expected',[(0,0),(3,0),(4,1)])
def test_authoritative_fourth_day_and_dedup(system,days,expected):
    eligible(system,days)
    evaluator.evaluate_once();evaluator.evaluate_once()
    assert len(events(system))==expected
    if expected:
        event=events(system)[0]
        assert event['category']=='medication_non_adherence' and event['severity']=='warning'
        assert event['source_reference']['streak_start_date']=='2026-12-08'
        assert system[1].routine_notification_jobs.count_documents({})==4
        assert {r['username'] for r in system[1].alert_recipients.find({})}=={'family_member@example.invalid','doctor@example.invalid'}

@pytest.mark.parametrize('kind',['taken','skipped','refused','unknown','partial','weekly','as_needed','discontinued','completed'])
def test_noneligible_medication_cases(system,kind):
    extra={}
    if kind=='weekly':extra={'schedule':{'kind':'weekly','timezone':'UTC','times':['08:00'],'weekdays':[1]}}
    if kind=='as_needed':extra={'schedule':{'kind':'as_needed','timezone':'UTC'}}
    if kind=='partial':extra={'schedule':{'kind':'daily','timezone':'UTC','times':['08:00','09:00']}}
    row,items=eligible(system,0,**extra)
    for item in items:
        day=item['scheduled_at'][:10]
        if kind=='unknown' and day=='2026-12-09':continue
        outcome='missed'
        if kind in {'taken','skipped','refused'} and day=='2026-12-09':outcome=kind
        if kind=='partial' and item['scheduled_at'][11:16]=='09:00':outcome='taken'
        kwargs={'actual_at':item['scheduled_at']} if outcome=='taken' else {'reason':'Synthetic reason'} if outcome=='skipped' else {}
        assert report(medsystem(system),row,item,outcome,**kwargs).status_code==201
    if kind in {'discontinued','completed'}:
        response=system[0].post(path(row)+'/lifecycle',headers=headers(system[2]['doctor']),json={'expected_version':1,'status':kind,'reason':'Synthetic course end'})
        assert response.status_code==200,response.text
    evaluator.evaluate_once()
    assert not events(system)


def test_summary_failure_isolated_and_legacy_ignored(system,monkeypatch):
    good,_=eligible(system);bad=medicine(medsystem(system),name='Synthetic capacity failure')
    original=evaluator.medication_schedule.summarize
    def bounded(row,now):
        if row['medication_id']==bad['medication_id']:raise HTTPException(422,'capacity')
        return original(row,now)
    monkeypatch.setattr(evaluator.medication_schedule,'summarize',bounded)
    system[1].medications.insert_one({'patient_id':'SYN-A','name':'Legacy'})
    system[1].medication_events.insert_one({'patient_id':'SYN-A','status':'missed','source':'medicine_box'})
    evaluator.evaluate_once()
    assert len(events(system))==1 and events(system)[0]['source_reference']['id']==good['medication_id']
    states={r['source_id']:r['state'] for r in system[1].alert_evaluation_status.find({})}
    assert states[bad['medication_id']]=='failed' and states[good['medication_id']]=='complete'


def test_correction_invalidates_unsent_preserves_delivered(system):
    row,items=eligible(system);evaluator.evaluate_once()
    db=system[1];event=events(system)[0]
    job=db.routine_notification_jobs.find_one({'channel':'in_app','username':'doctor@example.invalid'})
    assert delivery.process_job(job['_id'])['status']=='delivered'
    response=correct(medsystem(system),row,items[0],actual_at=items[0]['scheduled_at'])
    assert response.status_code==200,response.text
    delivery.deliver_once();evaluator.evaluate_once()
    assert events(system)[0]['status']=='invalidated'
    assert db.routine_notification_jobs.find_one({'_id':job['_id']})['status']=='delivered'
    assert db.routine_notification_jobs.count_documents({'status':'cancelled'})==3
    assert len(events(system)[0]['history'])>1


def test_measurement_periods_completion_and_due_transition(system):
    api,db,auth,clock=system;row=plan(system)
    evaluator.evaluate_once()
    initial=events(system)
    assert [e['category'] for e in initial]==['measurement_overdue','measurement_overdue','measurement_due']
    current=initial[-1]
    # A current reading cannot clear the two historical periods.
    response=api.post(BASE+'/periodic-measurements',headers=headers(auth['caregiver']),json=reading(row,'2026-12-12T06:00:00Z'))
    assert response.status_code==201,response.text
    evaluator.evaluate_once()
    assert [e['status'] for e in events(system)]==['open','open','resolved']
    late=api.post(BASE+'/periodic-measurements',headers=headers(auth['caregiver']),json=reading(row,'2026-12-10T06:00:00Z'))
    assert late.status_code==201
    evaluator.evaluate_once()
    assert [e['status'] for e in events(system)]==['resolved','open','resolved']
    assert events(system)[0]['source_reference']['measurement_id']==late.json()['measurement_id']
    clock[0]+=timedelta(days=1);evaluator.evaluate_once()
    assert db.unified_health_alerts.find_one({'_id':current['_id']})['status']=='resolved'
    assert len(events(system))==4


def test_due_to_overdue_same_event_and_patient_added(system):
    row=plan(system,effective='2026-12-12');evaluator.evaluate_once()
    first=events(system)[0]
    assert system[1].alert_recipients.count_documents({})==1
    system[3][0]+=timedelta(days=1);evaluator.evaluate_once()
    older=system[1].unified_health_alerts.find_one({'_id':first['_id']})
    assert older['category']=='measurement_overdue' and older['version']>first['version']
    assert system[1].alert_recipients.count_documents({'alert_id':first['_id']})==2

@pytest.mark.parametrize('kind',['as_needed','future','inactive','continuous'])
def test_no_inapplicable_measurement_obligations(system,kind):
    kwargs={'frequency':'as_needed'} if kind=='as_needed' else {'effective':'2027-01-01'} if kind=='future' else {}
    if kind=='continuous':kwargs.update(category='continuous_sensor',source='device',frequency='as_needed')
    row=plan(system,**kwargs)
    if kind=='inactive':
        response=system[0].post(BASE+'/monitoring-configurations/'+row['configuration_id']+'/deactivate',headers=headers(system[2]['doctor']),json={'expected_version':1})
        assert response.status_code==200,response.text
    evaluator.evaluate_once();assert not events(system)


def test_deactivation_keeps_historical_periods(system):
    row=plan(system);evaluator.evaluate_once()
    response=system[0].post(BASE+'/monitoring-configurations/'+row['configuration_id']+'/deactivate',headers=headers(system[2]['doctor']),json={'expected_version':1})
    assert response.status_code==200
    evaluator.evaluate_once()
    assert [e['status'] for e in events(system)]==['open','open','invalidated']


def test_configuration_change_preserves_old_periods(system):
    api,db,auth,clock=system;row=plan(system);evaluator.evaluate_once()
    body=deepcopy(row['configuration']);body['frequency']={'kind':'weekly'}
    response=api.put(BASE+'/monitoring-configurations/'+row['configuration_id'],headers=headers(auth['doctor']),json={'expected_version':1,'configuration':body})
    assert response.status_code==200,response.text
    evaluator.evaluate_once();assert all(e['source_version']==1 for e in events(system))
    clock[0]+=timedelta(days=1);evaluator.evaluate_once()
    assert len(events(system))==4 and events(system)[-1]['source_version']==2
    assert all(e['status']=='open' for e in events(system))


def test_history_bounds_are_explicit(system,monkeypatch):
    row=plan(system,effective='2020-01-01');monkeypatch.setattr(sources,'MAX_PERIODS',2)
    evaluator.evaluate_once()
    assert len(events(system))==2
    status=system[1].alert_evaluation_status.find_one({'source_id':row['configuration_id']})
    assert status['incomplete'] and status['state']=='incomplete'

@pytest.mark.parametrize('role',ROLES)
def test_all_roles_clinical_inbox_operations_and_patient_isolation(system,role):
    api,db,auth,clock=system;eligible(system);evaluator.evaluate_once();event=events(system)[0]
    allowed=role in ROLES[:4]
    for route in ['/health-alerts','/health-alerts/'+event['alert_id'],'/health-alerts/'+event['alert_id']+'/history','/health-alert-evaluations']:
        assert api.get(BASE+route,headers=auth[role]).status_code==(200 if allowed else 403)
        assert api.get((BASE+route).replace('SYN-A','SYN-FOREIGN'),headers=auth[role]).status_code==403
    assert api.get('/api/v1/notifications',headers=auth[role]).status_code==(200 if allowed else 403)
    assert api.get('/api/v1/notifications/operations',headers=auth[role]).status_code==(403 if allowed else 200)
    if allowed:
        response=api.get('/api/v1/notifications',headers=auth[role])
        assert response.json()['total']==(1 if role in ['doctor','family_member'] else 0)
    assert api.get('/api/v1/notification-preferences',headers=auth[role]).status_code==200


def test_receipts_independent_idempotent_and_revoked(system):
    api,db,auth,clock=system;eligible(system);evaluator.evaluate_once();event=events(system)[0]
    route=BASE+'/health-alerts/'+event['alert_id']+'/receipt'
    body={'expected_version':0,'action':'acknowledge'};h=headers(auth['doctor'],'ack-key-123')
    first=api.post(route,headers=h,json=body);assert first.status_code==200,first.text
    assert api.post(route,headers=h,json=body).json()==first.json()
    assert api.post(route,headers=h,json={**body,'action':'read'}).status_code==409
    assert api.post(route,headers=headers(auth['doctor']),json=body).status_code==409
    family=api.get(BASE+'/health-alerts/'+event['alert_id'],headers=auth['family_member']).json()
    assert family['own_notification']['state']=='unread'
    assert all(j['status']=='suppressed' for j in family['own_notification']['delivery'] if j['channel']=='email')
    assert events(system)[0]['status']=='open'
    db.users.update_one({'role':'doctor'},{'$set':{'patient_ids':[]}})
    assert api.post(route,headers=h,json=body).status_code==403
    assert api.get('/api/v1/notifications',headers=auth['doctor']).json()['total']==0


def test_owner_inactive_session_preferences_filters_and_empty(system):
    api,db,auth,clock=system
    assert api.get('/api/v1/notifications/unread-count',headers=auth['patient']).json()=={'count':0}
    plan(system);evaluator.evaluate_once()
    response=api.get(BASE+'/health-alerts',headers=auth['doctor'],params={'category':'measurement_overdue','offset':1,'limit':1})
    assert response.json()['total']==2 and len(response.json()['items'])==1
    assert api.get(BASE+'/health-alerts',headers=auth['doctor'],params={'start':'2026-12-01T00:00:00'}).status_code==422
    prefs={'expected_version':0,'in_app':False,'email':False};h=headers(auth['caregiver'],'preferences-123')
    assert api.post('/api/v1/notification-preferences',headers=h,json=prefs).status_code==200
    assert api.post('/api/v1/notification-preferences',headers=h,json=prefs).status_code==200
    assert api.get('/api/v1/notifications',headers=auth['caregiver']).json()['total']==0
    db.patients.update_one({'patient_id':'SYN-A'},{'$set':{'owner_username':'other@example.invalid'}})
    assert api.get(BASE+'/health-alerts',headers=auth['patient']).status_code==403
    db.users.update_one({'role':'doctor'},{'$set':{'is_active':False}})
    assert api.get(BASE+'/health-alerts',headers=auth['doctor']).status_code==401

@pytest.mark.parametrize('outcome,expected',[('accepted','delivered'),('retry','failed'),('permanent','cancelled'),('unknown','unknown'),('raise','unknown')])
def test_fake_delivery_outcomes(system,monkeypatch,outcome,expected):
    job=email_job(system,monkeypatch);fake=Fake(outcome)
    result=delivery.process_job(job['_id'],fake)
    assert result['status']==expected and result['attempts']==1 and len(fake.calls)==1
    again=delivery.process_job(job['_id'],fake)
    assert again['status']==expected and len(fake.calls)==1
    assert 'Sensitive provider' not in str(result)


def test_backoff_retry_limit(system,monkeypatch):
    job=email_job(system,monkeypatch);fake=Fake('retry')
    for attempt in range(1,4):
        result=delivery.process_job(job['_id'],fake)
        assert result['attempts']==attempt
        if attempt<3:system[3][0]=result['next_attempt_at']
    assert result['status']=='cancelled' and result['reason']=='retry_limit' and len(fake.calls)==3

@pytest.mark.parametrize('gate',['revoked','inactive','pending','unverified','disabled','preferences','no_source'])
def test_fresh_delivery_gates(system,monkeypatch,gate):
    job=email_job(system,monkeypatch);db=system[1];fake=Fake()
    if gate=='revoked':db.users.update_one({'role':'doctor'},{'$set':{'patient_ids':[]}})
    if gate=='inactive':db.users.update_one({'role':'doctor'},{'$set':{'is_active':False}})
    if gate=='pending':db.users.update_one({'role':'doctor'},{'$set':{'approval_status':'pending'}})
    if gate=='unverified':db.users.update_one({'role':'doctor'},{'$unset':{'email_verified_address':''}})
    if gate=='disabled':monkeypatch.setattr(settings,'routine_external_enabled',False)
    if gate=='preferences':db.routine_notification_preferences.update_one({'username':'doctor@example.invalid'},{'$set':{'email':False}})
    if gate=='no_source':db.medications.delete_many({}) # Synthetic fixture only: simulate missing authoritative source.
    result=delivery.process_job(job['_id'],fake)
    assert result['status'] in ['cancelled','suppressed'] and fake.calls==[] and result['attempts']==0


def test_concurrent_delivery_claims(system,monkeypatch):
    job=email_job(system,monkeypatch);entered=threading.Event();release=threading.Event()
    class Blocking(Fake):
        def send(self,destination,key):
            self.calls.append((destination,key));entered.set();assert release.wait(10);return 'accepted'
    fake=Blocking()
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(delivery.process_job,job['_id'],fake);assert entered.wait(10)
        second=pool.submit(delivery.process_job,job['_id'],fake).result()
        assert second['status']=='processing';release.set();assert first.result()['status']=='delivered'
    assert len(fake.calls)==1

@pytest.mark.parametrize('phase,expected,calls',[('prepared','delivered',1),('sending','unknown',0)])
def test_interrupted_worker_recovery(system,monkeypatch,phase,expected,calls):
    job=email_job(system,monkeypatch);fake=Fake()
    system[1].routine_notification_jobs.update_one({'_id':job['_id']},{'$set':{'status':'processing','phase':phase,'lease_token':'old','lease_until':NOW-timedelta(seconds=1)}})
    assert delivery.process_job(job['_id'],fake)['status']==expected
    assert len(fake.calls)==calls


def test_multi_recipient_no_recipient_and_default_external_off(system):
    api,db,auth,clock=system;eligible(system)
    doctor=db.users.find_one({'role':'doctor'});doctor.pop('_id');doctor.update(username='second@example.invalid',email='second@example.invalid')
    db.users.insert_one(doctor);evaluator.evaluate_once();delivery.deliver_once()
    assert db.routine_notification_jobs.count_documents({'channel':'in_app','status':'delivered'})==3
    assert db.routine_notification_jobs.count_documents({'channel':'email','status':'suppressed'})==3
    db.users.update_many({'role':{'$in':['doctor','family_member']}},{'$set':{'patient_ids':[]}})
    evaluator.evaluate_once();assert events(system)[0]['routing_state']=='no_authorized_recipient'


def test_emergency_projection_ack_does_not_touch_engine(system):
    api,db,auth,clock=system
    source={'event_id':'synthetic-emergency','patient_id':'SYN-A','severity':'critical','status':'active','created_at':NOW,
        'timeline':[{'at':NOW,'kind':'triggered','notes':'private','phone':'private'}],'contact_snapshot':{'phone':'private'}}
    db.emergency_events.insert_one(deepcopy(source));before=db.emergency_events.find_one({})
    legacy=db.alerts.insert_one({'patient_id':'SYN-A','severity':'high','message':'Private clinical text','created_at':NOW,'status':'new'}).inserted_id
    response=api.get(BASE+'/health-alerts',headers=auth['patient']);assert response.status_code==200
    assert response.json()['total']==2 and 'Private' not in response.text and 'contact_snapshot' not in response.text
    route=BASE+'/health-alerts/emergency:synthetic-emergency'
    r=api.post(route+'/receipt',headers=headers(auth['patient']),json={'expected_version':0,'action':'acknowledge'})
    assert r.status_code==200,r.text
    assert db.emergency_events.find_one({})==before
    assert api.get(route+'/history',headers=auth['doctor']).json()['items']==[{'at':'2026-12-12T07:00:00+00:00','action':'triggered'}]
    evaluator.evaluate_once();delivery.deliver_once()
    assert not events(system) and db.notification_jobs.count_documents({})==0 and db.routine_notification_jobs.count_documents({})==0
    assert api.get(BASE+'/health-alerts/legacy:'+str(legacy),headers=auth['doctor']).status_code==200


def test_cursor_restart_overlap_and_capacity_failure(system,monkeypatch):
    db=system[1]
    for ident in ['b','c','d']:db.synthetic_scan.insert_one({'_id':ident})
    visited=[]
    assert evaluator.scan('test',db.synthetic_scan,{},2,lambda r:visited.append(r['_id']))==2
    db.synthetic_scan.insert_one({'_id':'a'})
    evaluator.scan('test',db.synthetic_scan,{},2,lambda r:visited.append(r['_id']))
    evaluator.scan('test',db.synthetic_scan,{},2,lambda r:visited.append(r['_id']))
    assert set(visited)=={'a','b','c','d'}
    eligible(system)
    with ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(lambda _:evaluator.evaluate_once(),range(2)))
    assert len(events(system))==1 and db.routine_notification_jobs.count_documents({})==4
    api,_,auth,_=system;event=events(system)[0];before=db.alert_recipients.find_one({'username':'doctor@example.invalid'})
    monkeypatch.setattr(store,'MAX_BYTES',20)
    r=api.post(BASE+'/health-alerts/'+event['alert_id']+'/receipt',headers=headers(auth['doctor']),json={'expected_version':0,'action':'read'})
    assert r.status_code==409
    assert db.alert_recipients.find_one({'_id':before['_id']})==before


def test_continuous_corrected_overlap_and_distinct_later_streak(system,monkeypatch):
    job=email_job(system,monkeypatch);db=system[1];fake=Fake()
    assert delivery.process_job(job['_id'],fake)['status']=='delivered'
    row=db.medications.find_one({'schema_version':2});original=events(system)[0]['alert_id']
    # Extend the same streak for two more days; the event identity stays fixed.
    system[3][0]+=timedelta(days=2)
    for item in occurrences(medsystem(system),row,'2026-12-12','2026-12-13'):
        assert report(medsystem(system),row,item).status_code==201
    evaluator.evaluate_once();assert len(events(system))==1 and events(system)[0]['alert_id']==original
    early=occurrences(medsystem(system),row,'2026-12-08','2026-12-09')
    for item in early:
        assert correct(medsystem(system),row,item,actual_at=item['scheduled_at']).status_code==200
        evaluator.evaluate_once()
    new=db.unified_health_alerts.find_one({'status':'open'})
    assert new['alert_id']!=original and new['source_reference']['confirmed_missed_day_streak']==4
    delivery.deliver_once(transport=fake)
    assert len(fake.calls)==1
    latest=db.routine_notification_jobs.find_one({'alert_id':new['alert_id'],'username':'doctor@example.invalid','channel':'email'})
    assert latest['reason']=='overlapping_corrected_streak'
    # An actual Taken day splits a later genuinely distinct streak.
    system[3][0]=NOW+timedelta(days=7)
    for item in occurrences(medsystem(system),row,'2026-12-14','2026-12-18'):
        status='taken' if item['local_date']=='2026-12-14' else 'missed'
        assert report(medsystem(system),row,item,status,**({'actual_at':item['scheduled_at']} if status=='taken' else {})).status_code==201
    evaluator.evaluate_once();delivery.deliver_once(transport=fake)
    assert len(fake.calls)==2
    assert db.unified_health_alerts.count_documents({'status':'open'})==1
    assert db.unified_health_alerts.find_one({'status':'open'})['related_alert_id'] is None


def test_failed_revalidation_never_sends_or_invalidates(system,monkeypatch):
    job=email_job(system,monkeypatch);fake=Fake()
    def failure(*args):raise HTTPException(422,'Oversized source')
    monkeypatch.setattr(sources.medication,'summarize',failure)
    result=delivery.process_job(job['_id'],fake)
    assert result['status']=='failed' and not fake.calls and result['attempts']==0
    event=events(system)[0]
    assert event['status']=='open' and event['evaluation_state']=='failed'
    evaluator.reconcile_recipients(event)
    assert events(system)[0]['routing_state']=='evaluation_unavailable'


def test_private_notes_recipient_metadata_and_operational_privacy(system):
    api,db,auth,clock=system;eligible(system);evaluator.evaluate_once()
    db.clinical_notes.insert_one({'patient_id':'SYN-A','visibility':'private','body':'Secret clinical content'})
    for route in [BASE+'/health-alerts',BASE+'/health-alerts/'+events(system)[0]['alert_id'],'/api/v1/notifications']:
        response=api.get(route,headers=auth['family_member'])
        assert response.status_code==200
        for forbidden in ['Secret clinical','doctor@example.invalid','commands','lease_token','password','phone_encrypted']:
            assert forbidden not in response.text
    response=api.get('/api/v1/notifications/operations',headers=auth['technician'])
    assert response.status_code==200 and not response.json()['heartbeat_stale']
    assert 'SYN-A' not in response.text and 'example.invalid' not in response.text
    clock[0]+=timedelta(minutes=10)
    assert api.get('/api/v1/notifications/operations',headers=auth['admin']).json()['heartbeat_stale']


def test_preferences_do_not_disable_emergency_and_pending_invitation_not_recipient(system):
    api,db,auth,clock=system
    db.users.update_one({'role':'doctor'},{'$set':{'approval_status':'pending'}})
    db.invitations.insert_one({'patient_id':'SYN-A','role':'doctor','email':'invite@example.invalid','token_hash':'synthetic'})
    db.patient_contacts.update_one({'patient_id':'SYN-A','role':'doctor'},{'$set':{'email':'old@example.invalid'}},upsert=True)
    # Family can author a personal record without involving a pending doctor.
    row=medicine(medsystem(system),'family_member')
    for item in occurrences(medsystem(system),row):assert report(medsystem(system),row,item).status_code==201
    evaluator.evaluate_once()
    assert {r['username'] for r in db.alert_recipients.find({})}=={'family_member@example.invalid'}
    assert api.post('/api/v1/notification-preferences',headers=headers(auth['family_member']),json={'expected_version':0,'in_app':False,'email':False}).status_code==200
    db.emergency_events.insert_one({'event_id':'synthetic','patient_id':'SYN-A','severity':'critical','status':'active','created_at':NOW})
    inbox=api.get('/api/v1/notifications',headers=auth['family_member']).json()
    assert inbox['total']==1 and inbox['items'][0]['alert']['category']=='physiological_emergency'


def test_partial_multi_document_failure_recovers(system,monkeypatch):
    eligible(system);original=store.insert;failed=[False]
    def transient(collection,row):
        if collection.name=='routine_notification_jobs' and not failed[0]:
            failed[0]=True;raise RuntimeError('Synthetic interrupted write')
        return original(collection,row)
    monkeypatch.setattr(store,'insert',transient)
    evaluator.evaluate_once();evaluator.evaluate_once()
    assert len(events(system))==1 and system[1].routine_notification_jobs.count_documents({})==4
    assert system[1].alert_recipients.count_documents({})==2


def test_database_free_plan_and_disabled_worker(monkeypatch):
    from app.migrate_health_alerts import migrate
    from app.health_alert_worker import run
    monkeypatch.setattr(settings,'routine_alert_worker_enabled',False)
    assert len(migrate())==5
    assert run(once=True)==2


def test_routine_failure_cannot_block_emergency_engine(system,monkeypatch):
    from app.services import emergency
    monkeypatch.setattr(settings,'twilio_enabled',False)
    def unavailable(*args,**kwargs):raise RuntimeError('Synthetic routine-only failure')
    monkeypatch.setattr(evaluator,'scan',unavailable)
    with pytest.raises(RuntimeError):evaluator.evaluate_once()
    packet={'patient_id':'SYN-A','recorded_at':NOW,'heart_rate_bpm':82,'spo2_percent':98,'temperature_c':36.8,
        'movement_detected':False,'motion_event':'fall_detected','signal_quality':'good','fall_detected':True,'source':'simulator'}
    emergency.on_reading('SYN-A',packet);emergency.on_reading('SYN-A',packet)
    rows=list(system[1].emergency_events.find({'patient_id':'SYN-A','status':'active'}))
    assert len(rows)==1 and rows[0]['severity']=='critical'
    assert system[1].routine_notification_jobs.count_documents({})==0


def test_audit_retains_original_source_lifecycle_and_attempts(system):
    plan(system,effective='2026-12-12');evaluator.evaluate_once();original=events(system)[0]
    system[3][0]+=timedelta(days=1);evaluator.evaluate_once()
    event=system[1].unified_health_alerts.find_one({'_id':original['_id']})
    assert event['history'][0]['snapshot']['category']=='measurement_due'
    assert any(h['snapshot']['category']=='measurement_overdue' for h in event['history'])
    assert event['history'][0]==original['history'][0]
    delivery.deliver_once()
    job=system[1].routine_notification_jobs.find_one({'alert_id':original['_id'],'channel':'in_app'})
    assert any(h['snapshot']['attempts']==0 for h in job['history'])
    assert job['history'][-1]['snapshot']['status']=='delivered' and job['attempts']==1


def test_correction_waits_for_prior_inflight_delivery(system,monkeypatch):
    old=email_job(system,monkeypatch);db=system[1];fake=Fake()
    row=db.medications.find_one({'schema_version':2})
    system[3][0]+=timedelta(days=1)
    item=occurrences(medsystem(system),row,'2026-12-12','2026-12-12')[0]
    assert report(medsystem(system),row,item).status_code==201
    evaluator.evaluate_once()
    db.routine_notification_jobs.update_one({'_id':old['_id']},{'$set':{'status':'processing','phase':'sending','lease_token':'synthetic-inflight','lease_until':system[3][0]+timedelta(minutes=2)}})
    first=occurrences(medsystem(system),row)[0]
    assert correct(medsystem(system),row,first,actual_at=first['scheduled_at']).status_code==200
    evaluator.evaluate_once()
    event=db.unified_health_alerts.find_one({'status':'open'})
    new=db.routine_notification_jobs.find_one({'alert_id':event['alert_id'],'channel':'email','username':'doctor@example.invalid'})
    assert delivery.process_job(new['_id'],fake)['reason']=='related_delivery_in_progress'
    db.routine_notification_jobs.update_one({'_id':old['_id']},{'$set':{'status':'delivered','phase':None}})
    system[3][0]+=timedelta(minutes=5)
    assert delivery.process_job(new['_id'],fake)['reason']=='overlapping_corrected_streak'
    assert fake.calls==[]
