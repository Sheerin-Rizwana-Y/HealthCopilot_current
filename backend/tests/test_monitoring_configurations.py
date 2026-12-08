from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
import uuid
import pytest
from bson import BSON
from test_profiles import accounts,login,ROLES
from app import monitoring_configurations as monitoring

BASE='/api/v1/patients/SYN-A/monitoring-configurations'

@pytest.fixture
def system(accounts,monkeypatch):
    api,db=accounts
    monkeypatch.setattr(monitoring,'db',db)
    return api,db,login(api,'doctor')

def headers(auth,key=None):
    return {**auth,'Idempotency-Key':key or uuid.uuid4().hex}

def config(parameter='blood_pressure',context='default',frequency='weekly'):
    components=[{'identifier':'systolic','name':'Systolic','unit':'mmHg'},
        {'identifier':'diastolic','name':'Diastolic','unit':'mmHg'}] if parameter=='blood_pressure' else [{'identifier':'value','name':'Value','unit':'custom-unit'}]
    return {'parameter_id':parameter,'context':context,'configuration':{
        'parameter_name':parameter,'monitoring_reason':'Synthetic doctor-selected reason',
        'category':'periodic_measurement','source':'manual','structure':'multi' if len(components)>1 else 'single',
        'components':components,'frequency':{'kind':frequency},'effective_date':'2026-01-01'}}

def create(system,body=None,key=None):
    api,_,auth=system
    r=api.post(BASE,headers=headers(auth,key),json=body or config())
    assert r.status_code==201,r.text
    return r.json()


def test_patient_specific_conditions_and_contexts(system):
    api,db,auth=system
    bp=create(system)
    assert len(api.get(BASE,headers=auth).json())==1 # hypertension only
    assert len(bp['configuration']['components'])==2
    assert all(c['reference_range'] is None and c['monitoring_thresholds'] is None for c in bp['configuration']['components'])
    for context in ('fasting','random','post_meal'):create(system,config('glucose',context))
    assert len(api.get(BASE,headers=auth).json())==4 # hypertension + diabetes
    db.users.update_one({'role':'doctor'},{'$set':{'patient_ids':['SYN-A','SYN-B']}})
    for parameter in ('tsh','t3','t4'):
        body=config(parameter);body['configuration']['source']='laboratory'
        assert api.post(BASE.replace('SYN-A','SYN-B'),headers=headers(auth),json=body).status_code==201
    assert len(api.get(BASE.replace('SYN-A','SYN-B'),headers=auth).json())==3
    for parameter in ('hba1c','weight','custom_grip_strength'):create(system,config(parameter))
    assert db.patients.find_one({'patient_id':'SYN-A'}).get('diagnosis') is None

@pytest.mark.parametrize('frequency',['daily','weekly','biweekly','monthly','quarterly','as_needed','custom'])
def test_frequencies(system,frequency):
    body=config(frequency=frequency)
    if frequency=='custom':body['configuration']['frequency'].update(interval=3,interval_unit='weeks')
    assert create(system,body)['configuration']['frequency']['kind']==frequency


def test_lifecycle_history_units_ranges_and_retry(system):
    api,db,auth=system
    original=create(system,key='creation-key');path=BASE+'/'+original['configuration_id']
    body=deepcopy(original['configuration']);body['frequency']={'kind':'daily'}
    body['components'][0]['reference_range']={'lower':80,'upper':140}
    body['components'][0]['monitoring_thresholds']={'upper':180}
    body['clinical_instructions']='Synthetic doctor instruction'
    update={'expected_version':1,'configuration':body}
    r=api.put(path,headers=headers(auth,'update-key'),json=update)
    assert r.status_code==200 and r.json()['version']==2
    assert api.put(path,headers=headers(auth,'update-key'),json=update).status_code==200
    update['configuration']['clinical_instructions']='Different'
    assert api.put(path,headers=headers(auth,'update-key'),json=update).status_code==409
    history=api.get(path+'/history',headers=auth).json()
    assert len(history)==2 and history[0]['snapshot']==original
    assert history[1]['snapshot']['configuration']['components'][0]['reference_range']['upper']==140
    assert 'fingerprint' not in history[0] and 'command_key' not in history[0]
    assert api.post(path+'/deactivate',headers=headers(auth),json={'expected_version':2}).status_code==200
    assert api.get(BASE,headers=auth).json()==[]
    assert len(api.get(BASE,params={'status':'inactive'},headers=auth).json())==1
    assert api.post(BASE,headers=headers(auth),json=config()).status_code==409
    assert api.post(path+'/activate',headers=headers(auth),json={'expected_version':3}).status_code==200
    assert api.post(path+'/activate',headers=headers(auth),json={'expected_version':4}).status_code==422
    assert len(api.get(path+'/history',headers=auth).json())==4
    assert len(api.get(path+'/history',params={'offset':1,'limit':1},headers=auth).json())==1


def test_duplicates_concurrency_and_storage(system,monkeypatch):
    api,db,auth=system
    with ThreadPoolExecutor(max_workers=3) as pool:
        results=list(pool.map(lambda _:api.post(BASE,headers=headers(auth,'same-create'),json=config()),range(3)))
    assert all(r.status_code==201 for r in results) and db.monitoring_configurations.count_documents({})==1
    row=results[0].json();path=BASE+'/'+row['configuration_id']
    alias=config();alias['parameter_id']=' BP '
    assert api.post(BASE,headers=headers(auth),json=alias).status_code==409
    def update(n):
        body=deepcopy(row['configuration']);body['clinical_instructions']=str(n)
        return api.put(path,headers=headers(auth),json={'expected_version':1,'configuration':body})
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(update,range(2)))
    assert sorted(r.status_code for r in results)==[200,409]
    stored=db.monitoring_configurations.find_one({'patient_id':'SYN-A'})
    before=deepcopy(stored)
    monkeypatch.setattr(monitoring,'MAX_BYTES',len(BSON.encode(stored))+monitoring.DEACTIVATION_RESERVE)
    body=deepcopy(row['configuration']);body['clinical_instructions']='more'
    assert api.put(path,headers=headers(auth),json={'expected_version':2,'configuration':body}).status_code==409
    assert db.monitoring_configurations.find_one({'patient_id':'SYN-A'})==before
    assert api.post(path+'/deactivate',headers=headers(auth),json={'expected_version':2}).status_code==200
    assert len(api.get(path+'/history',headers=auth).json())==3

@pytest.mark.parametrize('role',ROLES)
def test_all_roles_scope_and_mass_assignment(system,role):
    api,db,_=system
    row=create(system);auth=login(api,role);path=BASE+'/'+row['configuration_id']
    for target in (BASE,path,path+'/history'):
        assert api.get(target,headers=auth).status_code==(200 if role in ROLES[:4] else 403)
        assert api.get(target.replace('SYN-A','SYN-B'),headers=auth).status_code==403
        assert api.get(target).status_code==401
    body=deepcopy(row['configuration']);body['clinical_instructions']='updated'
    assert api.put(path,headers=headers(auth),json={'expected_version':1,'configuration':body}).status_code==(200 if role=='doctor' else 403)
    assert api.post(BASE,headers=headers(auth),json=config('weight')).status_code==(201 if role=='doctor' else 403)
    assert api.post(path+'/deactivate',headers=headers(auth),json={'expected_version':2}).status_code==(200 if role=='doctor' else 403)
    if role in ROLES[:4]:
        db.users.update_one({'role':role},{'$set':{'patient_ids':[]}})
        assert api.get(path,headers=auth).status_code==403


def test_nested_ownership_inactive_and_input_validation(system):
    api,db,auth=system
    row=create(system);path=BASE+'/'+row['configuration_id']
    db.users.update_one({'role':'doctor'},{'$set':{'patient_ids':['SYN-A','SYN-B']}})
    assert api.get(path.replace('SYN-A','SYN-B'),headers=auth).status_code==404
    cases=[]
    for patch in ({'parameter_id':'arbitrary'},{'parameter_id':'bad.id'},{'parameter_id':'glucose','context':'other'},{'status':'deleted'},{'patient_id':'SYN-B'},{'configuring_doctor':'admin'}):
        body=config();body.update(patch);cases.append(body)
    for patch in ({'structure':'single'},{'effective_date':'bad'},{'effective_date':'1800-01-01'},
        {'category':'event_based'},{'category':'continuous_sensor','source':'manual'},
        {'frequency':{'kind':'custom'}},{'frequency':{'kind':'daily','interval':3,'interval_unit':'days'}},
        {'frequency':{'kind':'custom','interval':0,'interval_unit':'days'}},
        {'frequency':{'kind':'custom','interval':True,'interval_unit':'days'}}):
        body=config();body['configuration'].update(patch);cases.append(body)
    for patch in ({'unit':' '},{'reference_range':{'lower':10,'upper':2}},{'reference_range':{}},
        {'monitoring_thresholds':{'lower':True}},{'identifier':'diastolic'}):
        body=config();body['configuration']['components'][0].update(patch);cases.append(body)
    for body in cases:
        assert api.post(BASE,headers=headers(auth),json=body).status_code==422,body
    db.users.update_one({'role':'doctor'},{'$set':{'is_active':False}})
    assert api.get(path,headers=auth).status_code==401


def test_distinct_contexts_and_competing_creations(system):
    api,db,auth=system
    create(system,config(context='seated'))
    create(system,config(context='standing'))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:api.post(BASE,headers=headers(auth),json=config('weight')),range(2)))
    assert sorted(r.status_code for r in results)==[201,409]
    assert db.monitoring_configurations.count_documents({})==3
