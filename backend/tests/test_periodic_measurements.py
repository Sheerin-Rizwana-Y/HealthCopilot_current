from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone,timedelta
import pytest
from test_profiles import accounts,login,ROLES
from test_monitoring_configurations import config,headers
from app import monitoring_configurations as monitoring,periodic_measurements as measurements
from app import measurement_schedule as calendar_rules
from app.migrate_measurements import migrate

UTC=timezone.utc
NOW=datetime(2026,3,15,12,tzinfo=UTC)
BASE='/api/v1/patients/SYN-A'

@pytest.fixture
def system(accounts,monkeypatch):
    api,db=accounts
    monkeypatch.setattr(monitoring,'db',db);monkeypatch.setattr(measurements,'db',db)
    monkeypatch.setattr(measurements,'utcnow',lambda:NOW)
    migrate(db.periodic_measurements,True)
    class Clock(datetime):
        @classmethod
        def now(cls,tz=None):return NOW
    monkeypatch.setattr(monitoring,'datetime',Clock)
    return api,db,login(api,'caregiver'),login(api,'doctor')

def plan(system,parameter='blood_pressure',context='default',frequency='daily',effective='2026-03-01',**fields):
    api,_,_,doctor=system
    body=config(parameter,context,frequency if isinstance(frequency,str) else 'custom');body['configuration']['effective_date']=effective
    if isinstance(frequency,dict):body['configuration']['frequency']=frequency
    body['configuration'].update(fields)
    r=api.post(BASE+'/monitoring-configurations',headers=headers(doctor),json=body)
    assert r.status_code==201,r.text
    return r.json()

def reading(row,at='2026-03-15T09:00:00Z',value=120):
    return {'configuration_id':row['configuration_id'],'configuration_version':row['version'],
        'values':{c['identifier']:{'value':value,'unit':c['unit']} for c in row['configuration']['components']},
        'measured_at':at,'source':row['configuration']['source']}

def submit(system,row,body=None,key=None):
    api,_,caregiver,_=system
    return api.post(BASE+'/periodic-measurements',headers=headers(caregiver,key),json=body or reading(row))

def get_schedule(system,row,**query):
    api,_,caregiver,_=system
    r=api.get(BASE+'/monitoring-schedules/'+row['configuration_id'],headers=caregiver,params=query)
    assert r.status_code==200,r.text
    return r.json()


def test_parameters_ranges_and_actual_history(system):
    api,db,caregiver,_=system
    bp=plan(system)
    assert db.monitoring_configurations.count_documents({})==1
    result=submit(system,bp,reading(bp,value=999)).json()
    assert result['values']['systolic']['value']==999
    assert result['range_comparisons']['systolic']=='no_configured_range'
    for p,c in [('glucose','fasting'),('glucose','random'),('glucose','post_meal'),('hba1c','default'),('tsh','default'),('t3','default'),('t4','default'),('weight','default'),('custom_hand_strength','default')]:
        row=plan(system,p,c)
        assert submit(system,row).status_code==201
    custom=plan(system,'custom_pair',components=[{'identifier':'left','name':'Left','unit':'x','reference_range':{'lower':10,'upper':20}},
        {'identifier':'right','name':'Right','unit':'y','reference_range':{'upper':20}}],structure='multi')
    body=reading(custom,value=15);body['values']['left']['value']=5;body['values']['right']['value']=25
    r=submit(system,custom,body)
    assert r.status_code==201
    assert r.json()['range_comparisons']=={'left':'below_configured_range','right':'above_configured_range'}
    body=reading(custom,value=15)
    assert submit(system,custom,body).json()['range_comparisons']['left']=='within_configured_range'
    listed=api.get(BASE+'/periodic-measurements',headers=caregiver,params={'parameter_id':'glucose','context':'fasting'}).json()
    assert len(listed)==1
    assert api.get(BASE+'/periodic-measurements/'+result['measurement_id'],headers=caregiver).json()==result
    assert len(api.get(BASE+'/periodic-measurements',headers=caregiver,params={'limit':2,'offset':1}).json())==2


def test_invalid_readings_and_idempotent_race(system):
    api,db,caregiver,_=system;row=plan(system)
    body=reading(row)
    variants=[]
    for patch in [{'measured_at':'2027-01-01T00:00:00Z'},{'measured_at':'2026-03-15T09:00:00'},
        {'measured_at':1},{'source':'laboratory'},{'patient_id':'SYN-B'}]:
        item=deepcopy(body);item.update(patch);variants.append(item)
    for patch in [{'value':True},{'value':'120'},{'unit':'wrong'}]:
        item=deepcopy(body);item['values']['systolic'].update(patch);variants.append(item)
    item=deepcopy(body);del item['values']['diastolic'];variants.append(item)
    for item in variants:assert submit(system,row,item).status_code==422,item
    # Raw JSON checks nonfinite input without the client's strict encoder.
    raw='{"configuration_id":"'+row['configuration_id']+'","configuration_version":1,"values":{"systolic":{"value":NaN,"unit":"mmHg"}},"measured_at":"2026-03-15T09:00:00Z","source":"manual"}'
    assert api.post(BASE+'/periodic-measurements',headers={**headers(caregiver),'Content-Type':'application/json'},content=raw).status_code==422
    with ThreadPoolExecutor(max_workers=3) as pool:results=list(pool.map(lambda _:submit(system,row,body,'same-measurement'),range(3)))
    assert all(r.status_code==201 for r in results)
    assert db.periodic_measurements.count_documents({})==1
    body['notes']='Changed'
    assert submit(system,row,body,'same-measurement').status_code==409


def test_snapshot_version_late_entry_and_trends(system,monkeypatch):
    api,db,caregiver,doctor=system
    row=plan(system,'weight')
    first=submit(system,row,reading(row,value=10)).json()
    assert submit(system,row,reading(row,at='2026-03-14T10:00:00Z',value=20)).status_code==201
    updated=deepcopy(row['configuration']);updated['components'][0]['unit']='different-unit'
    updated['components'][0]['reference_range']={'lower':100,'upper':200}
    r=api.put(BASE+'/monitoring-configurations/'+row['configuration_id'],headers=headers(doctor),json={'expected_version':1,'configuration':updated})
    assert r.status_code==200
    newer=r.json()
    # Edit begins at next old-period boundary; the existing day's completion survives.
    assert get_schedule(system,row)['status']=='completed'
    assert submit(system,row,reading(row,at='2026-03-13T12:00:00Z',value=30)).status_code==201
    monkeypatch.setattr(measurements,'utcnow',lambda:NOW+timedelta(days=2))
    wrong=reading(row,at='2026-03-16T09:00:00Z')
    assert submit(system,row,wrong).status_code==409
    r=submit(system,newer,reading(newer,at='2026-03-16T09:00:00Z',value=150))
    assert r.status_code==201 and r.json()['range_comparisons']['value']=='within_configured_range'
    assert api.get(BASE+'/periodic-measurements/'+first['measurement_id'],headers=caregiver).json()==first
    trend=api.get(BASE+'/periodic-measurements/trends',params={'configuration_id':row['configuration_id']},headers=caregiver).json()
    assert len(trend['groups'])==2
    series=trend['groups'][0]['components']['value']
    assert (series['minimum'],series['maximum'],series['average'])==(10,30,20)
    assert len(series['points'])==3
    assert trend['groups'][1]['components']['value']['unit']=='different-unit'
    latest=api.get(BASE+'/periodic-measurements/latest',params={'configuration_id':row['configuration_id']},headers=caregiver).json()
    assert latest['configuration_version']==2
    filtered=api.get(BASE+'/periodic-measurements',params={'configuration_id':row['configuration_id'],'start':'2026-03-14T00:00:00Z','end':'2026-03-15T00:00:00Z'},headers=caregiver).json()
    assert len(filtered)==1

@pytest.mark.parametrize('kind',['daily','weekly','biweekly','monthly','quarterly','custom','as_needed'])
def test_frequency_and_missing_states(system,kind):
    fields={}
    if kind=='custom':fields['frequency']={'kind':'custom','interval':2,'interval_unit':'days'}
    row=plan(system,frequency=fields.get('frequency',kind))
    state=get_schedule(system,row)
    if kind=='as_needed':
        assert state['status']=='as_needed' and state['next_scheduled_at'] is None
    else:
        assert state['status'] in ('due','overdue')
        assert state['current_period']['status']=='due'
        assert state['next_scheduled_at']>state['as_of']
    assert submit(system,row).status_code==201
    assert get_schedule(system,row)['status']==('as_needed' if kind=='as_needed' else 'completed')


def test_month_end_timezone_future_inactive_and_pending_edit(system,monkeypatch):
    api,db,caregiver,doctor=system
    row=plan(system,frequency='monthly',effective='2026-01-31')
    state=get_schedule(system,row)
    assert state['current_period']['start'].startswith('2026-02-28')
    assert state['current_period']['end'].startswith('2026-03-31')
    result=submit(system,row,reading(row,at='2026-03-01T00:30:00+05:30')).json()
    assert result['measured_at'].startswith('2026-02-28T19:00:00')
    assert result['period']['period_id']==state['current_period']['period_id']
    # Pending update then immediate deactivation must not leave old config active.
    changed=deepcopy(row['configuration']);changed['frequency']={'kind':'weekly'}
    path=BASE+'/monitoring-configurations/'+row['configuration_id']
    assert api.put(path,headers=headers(doctor),json={'expected_version':1,'configuration':changed}).status_code==200
    assert api.post(path+'/deactivate',headers=headers(doctor),json={'expected_version':2}).status_code==200
    assert get_schedule(system,row)['status']=='inactive'
    assert submit(system,row,reading(row,at=NOW.isoformat())).status_code==409
    assert submit(system,row,reading(row,at='2026-02-10T00:00:00Z')).status_code==201
    future=plan(system,'weight',effective='2027-01-01')
    assert get_schedule(system,future)['status']=='upcoming'
    assert submit(system,future).status_code==409
    continuous=plan(system,'custom_sensor',category='continuous_sensor',source='device')
    assert submit(system,continuous).status_code==422

@pytest.mark.parametrize('role',ROLES)
def test_roles_and_isolation(system,role):
    api,db,_,_=system;row=plan(system);measurement=submit(system,row).json();auth=login(api,role)
    targets=[BASE+'/periodic-measurements',BASE+'/periodic-measurements/'+measurement['measurement_id'],
        BASE+'/periodic-measurements/latest?configuration_id='+row['configuration_id'],
        BASE+'/periodic-measurements/trends?configuration_id='+row['configuration_id'],
        BASE+'/monitoring-schedules/'+row['configuration_id']]
    for target in targets:
        assert api.get(target,headers=auth).status_code==(200 if role in ROLES[:4] else 403)
        assert api.get(target.replace('SYN-A','SYN-B'),headers=auth).status_code==403
        assert api.get(target).status_code==401
    assert api.post(BASE+'/periodic-measurements',headers=headers(auth),json=reading(row)).status_code==(201 if role=='caregiver' else 403)
    if role in ROLES[:4]:
        db.users.update_one({'role':role},{'$set':{'patient_ids':['SYN-A','SYN-B']}})
        assert api.get(targets[1].replace('SYN-A','SYN-B'),headers=auth).status_code==(403 if role=='patient' else 404)
        db.users.update_one({'role':role},{'$set':{'patient_ids':[]}})
        assert api.get(targets[0],headers=auth).status_code==403


def test_calendar_custom_months_and_leap_year():
    snap={'configuration':{'effective_date':'2024-01-31','frequency':{'kind':'custom','interval':1,'interval_unit':'months'}}}
    assert calendar_rules.boundary(snap,1).date().isoformat()=='2024-02-29'
    assert calendar_rules.boundary(snap,2).date().isoformat()=='2024-03-31'
    for unit in ('hours','days','weeks'):
        snap['configuration']['frequency']={'kind':'custom','interval':2,'interval_unit':unit}
        assert calendar_rules.boundary(snap,1)>calendar_rules.boundary(snap,0)


def test_partial_reactivation_late_completion_and_bp_series(system,monkeypatch):
    api,db,caregiver,doctor=system
    row=plan(system);path=BASE+'/monitoring-configurations/'+row['configuration_id']
    before=get_schedule(system,row)
    assert before['status']=='overdue' and before['upcoming_period']['status']=='upcoming'
    result=submit(system,row,reading(row,at='2026-03-14T09:00:00Z')).json()
    after=get_schedule(system,row)
    assert next(p for p in after['periods'] if p['period_id']==result['period']['period_id'])['status']=='completed'
    body=reading(row);body['values']['diastolic']['value']=80
    assert submit(system,row,body).status_code==201
    trend=api.get(BASE+'/periodic-measurements/trends',params={'configuration_id':row['configuration_id']},headers=caregiver).json()
    assert trend['groups'][0]['components']['systolic']['average']==120
    assert trend['groups'][0]['components']['diastolic']['average']==100
    assert api.post(path+'/deactivate',headers=headers(doctor),json={'expected_version':1}).status_code==200
    assert api.post(path+'/activate',headers=headers(doctor),json={'expected_version':2}).status_code==200
    monkeypatch.setattr(measurements,'utcnow',lambda:NOW+timedelta(days=1))
    periods=get_schedule(system,row)['periods']
    assert any(p['start'].startswith('2026-03-15T12:00:00') for p in periods)
    migrate(db.periodic_measurements,True)
    assert 'measurement_period' in db.periodic_measurements.index_information()
