"""Real authentication and disposable synthetic MongoDB; no application DB/startup."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
import uuid
import pytest
from test_profiles import accounts, login, ROLES
from app import symptom_episodes as episodes, symptom_schemas as schemas
from app.migrate_symptoms import migrate

BASE = '/api/v1/patients/SYN-A/symptom-episodes'
NOW = datetime(2026, 1, 10, 12, tzinfo=timezone.utc)

@pytest.fixture
def system(accounts, monkeypatch):
    api, db = accounts
    monkeypatch.setattr(episodes, 'db', db)
    monkeypatch.setattr(episodes, 'utcnow', lambda: NOW)
    monkeypatch.setattr(schemas, 'utcnow', lambda: NOW)
    migrate(db.symptom_episodes, apply=True)
    return api, db, login(api, 'caregiver')

def headers(auth, key=None):
    return {**auth, 'Idempotency-Key': key or uuid.uuid4().hex}

def create(system, body=None, key=None):
    api, db, auth = system
    return api.post(BASE, headers=headers(auth,key), json=body or {'name':'Fever','severity':'mild','onset_at':'2026-01-01'})

@pytest.mark.parametrize('name', ['Fever','Cough','Cold','Headache','Dizziness','Fatigue','Body pain','Custom seasonal observation'])
def test_create_common_custom_and_unverified(system,name):
    api, db, auth = system
    result = create(system, {'name':name,'category':'seasonal illness','severity':'severe','onset_at':'2026-01-01',
        'body_location':'head','side':'both','pain_score':9,'temperature':42.5,'temperature_unit':'C',
        'description':'Synthetic description','notes':'Synthetic observation','occurrence_pattern':'temporary'})
    assert result.status_code == 201, result.text
    row = result.json()
    assert row['verification_status'] == 'unverified' and row['reporter_role'] == 'caregiver'
    assert row['reported_by'] == 'caregiver@example.invalid' and row['name'] == name
    assert row['onset_precision'] == 'date' and row['duration_is_approximate']
    assert row['temperature'] == 42.5 and row['version'] == 1 and row['status'] == 'active'
    assert 'observations' not in row and 'command_key' not in result.text and '_id' not in row
    events = api.get(BASE+'/'+row['episode_id']+'/observations',headers=auth).json()
    assert len(events) == 1 and events[0]['kind'] == 'created'
    assert not {'fingerprint','command_key'} & events[0].keys()

@pytest.mark.parametrize('extra', [ {'severity':'critical'}, {'pain_score':11}, {'pain_score':-1}, {'pain_score':2.5},
    {'pain_score':True}, {'temperature':True,'temperature_unit':'C'}, {'temperature':37}, {'temperature_unit':'F'},
    {'temperature':-500,'temperature_unit':'F'}, {'temperature':37,'temperature_unit':'K'}, {'onset_at':'2026-02-30'},
    {'onset_at':'2027-01-01'}, {'onset_at':'2026-01-01T12:00:00'}, {'name':'   '}, {'verification_status':'confirmed'},
    {'reported_by':'another'}, {'patient_id':'SYN-B'}, {'status':'resolved'} ])
def test_validation_and_mass_assignment(system,extra):
    r=create(system, {'name':'Cough','severity':'mild','onset_at':'2026-01-01',**extra})
    assert r.status_code == 422
    assert system[1].symptom_episodes.count_documents({}) == 0


def test_lifecycle_history_duration_filters_and_recurrence(system,monkeypatch):
    api, db, auth = system
    row=create(system).json(); path=BASE+'/'+row['episode_id']
    original=db.symptom_episodes.find_one({})['observations'][0]
    for version,status in [(1,'worsening'),(2,'improving'),(3,'active')]:
        r=api.post(path+'/observations',headers=headers(auth),json={'expected_version':version,'status':status,'notes':'Synthetic change'})
        assert r.status_code == 200 and r.json()['version'] == version+1
    r=api.post(path+'/resolve',headers=headers(auth),json={'expected_version':4,'notes':'Resolved after observation'})
    assert r.status_code == 200
    resolved=r.json()
    assert resolved['status'] == 'resolved' and resolved['duration_seconds'] == 9*86400+12*3600
    monkeypatch.setattr(episodes,'utcnow',lambda:NOW+timedelta(days=2))
    monkeypatch.setattr(schemas,'utcnow',lambda:NOW+timedelta(days=2))
    assert api.get(path,headers=auth).json()['duration_seconds'] == resolved['duration_seconds']
    history=api.get(path+'/observations',headers=auth).json()
    assert [e['version'] for e in history] == [1,2,3,4,5]
    assert all(e['reported_by'] == 'caregiver@example.invalid' and e['recorded_at'] for e in history)
    assert db.symptom_episodes.find_one({})['observations'][0] == original
    assert api.get(BASE+'?status=ongoing',headers=auth).json() == []
    assert len(api.get(BASE+'?status=resolved',headers=auth).json()) == 1
    assert len(api.get(path+'/observations?offset=1&limit=2',headers=auth).json()) == 2
    assert api.post(path+'/observations',headers=headers(auth),json={'expected_version':5,'severity':'severe'}).status_code == 409
    recurring=create(system,{'name':'Fever','severity':'mild','onset_at':'2026-01-11','previous_episode_id':row['episode_id'],'occurrence_pattern':'recurring'})
    assert recurring.status_code == 201 and recurring.json()['episode_id'] != row['episode_id']
    assert recurring.json()['previous_episode_id'] == row['episode_id']
    assert len(api.get(BASE+'?status=ongoing',headers=auth).json()) == 1
    assert api.get(BASE+'?status=invalid',headers=auth).status_code == 422


def test_idempotency_conflicts_concurrency_and_clear_measurement(system):
    api, db, auth=system
    body={'name':'Fever','severity':'mild','onset_at':'2026-01-01','temperature':40,'temperature_unit':'C'}
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows=list(pool.map(lambda _:create(system,body,'same-create-key'),range(4)))
    assert all(r.status_code == 201 for r in rows)
    assert db.symptom_episodes.count_documents({}) == 1
    assert create(system,{**body,'name':'Cough'},'same-create-key').status_code == 409
    path=BASE+'/'+rows[0].json()['episode_id']
    command={'expected_version':1,'severity':'severe'}
    with ThreadPoolExecutor(max_workers=4) as pool:
        updates=list(pool.map(lambda _:api.post(path+'/observations',headers=headers(auth,'same-update-key'),json=command),range(4)))
    assert all(r.status_code == 200 for r in updates)
    assert len(api.get(path+'/observations',headers=auth).json()) == 2
    changed={**command,'temperature':None,'temperature_unit':None}
    assert api.post(path+'/observations',headers=headers(auth,'same-update-key'),json=changed).status_code == 409
    with ThreadPoolExecutor(max_workers=2) as pool:
        updates=list(pool.map(lambda status:api.post(path+'/observations',headers=headers(auth),json={'expected_version':2,'status':status}),['improving','worsening']))
    assert sorted(r.status_code for r in updates) == [200,409]
    assert len(api.get(path+'/observations',headers=auth).json()) == 3
    clear=api.post(path+'/observations',headers=headers(auth),json={'expected_version':3,'temperature':None,'temperature_unit':None})
    assert clear.status_code == 200 and clear.json()['temperature'] is None
    assert api.post(path+'/observations',headers=headers(auth),json={'expected_version':4,'temperature':None}).status_code == 422
    assert api.post(path+'/observations',headers=headers(auth),json={'expected_version':4,'temperature':None,'temperature_unit':None}).status_code == 422
    resolve={'expected_version':4,'notes':'Resolved'}
    assert api.post(path+'/resolve',headers=headers(auth,'resolve-key'),json=resolve).status_code == 200
    assert api.post(path+'/resolve',headers=headers(auth,'resolve-key'),json=resolve).status_code == 200
    assert len(api.get(path+'/observations',headers=auth).json()) == 5

@pytest.mark.parametrize('role',ROLES)
def test_role_scope_revocation_and_nested_ownership(system,role):
    api,db,_=system
    row=create(system).json(); path=BASE+'/'+row['episode_id']; auth=login(api,role)
    for suffix in ['', '/'+row['episode_id'], '/'+row['episode_id']+'/observations']:
        r=api.get(BASE+suffix,headers=auth)
        assert r.status_code == (200 if role in ROLES[:4] else 403)
        assert r.headers['cache-control'] == 'no-store'
        assert api.get((BASE+suffix).replace('SYN-A','SYN-B'),headers=auth).status_code == 403
    for suffix,body in [('',{'name':'Cold','severity':'mild','onset_at':'2026-01-01'}),
        ('/'+row['episode_id']+'/observations',{'expected_version':1,'severity':'severe'}),
        ('/'+row['episode_id']+'/resolve',{'expected_version':2,'notes':'Resolved'})]:
        r=api.post(BASE+suffix,headers=headers(auth),json=body)
        assert r.status_code == (201 if suffix == '' else 200) if role == 'caregiver' else r.status_code == 403
    if role in ROLES[:4]:
        db.users.update_one({'role':role},{'$set':{'patient_ids':[]}})
        assert api.get(path,headers=auth).status_code == 403
        assert api.post(path+'/observations',headers=headers(auth),json={'expected_version':3,'severity':'mild'}).status_code == 403
    assert api.get(path).status_code == 401


def test_invalid_links_transitions_dates_and_noop(system):
    api,db,auth=system
    row=create(system).json(); path=BASE+'/'+row['episode_id']
    assert create(system,{'name':'Cold','severity':'mild','onset_at':'2026-01-02','previous_episode_id':row['episode_id']}).status_code == 409
    for body in [{'expected_version':1}, {'expected_version':1,'severity':'mild'}, {'expected_version':1,'status':'resolved'}, {'expected_version':1,'severity':None}]:
        assert api.post(path+'/observations',headers=headers(auth),json=body).status_code == 422
    for stamp in ['2025-12-31T00:00:00Z','2027-01-01T00:00:00Z','2026-01-10T12:00:00']:
        assert api.post(path+'/resolve',headers=headers(auth),json={'expected_version':1,'notes':'Resolved','resolved_at':stamp}).status_code == 422
    db.users.update_one({'role':'caregiver'},{'$set':{'patient_ids':['SYN-A','SYN-B']}})
    foreign=api.post(BASE.replace('SYN-A','SYN-B'),headers=headers(auth),json={'name':'Cold','severity':'mild','onset_at':'2026-01-01'}).json()
    for suffix in ['', '/observations']:
        assert api.get(BASE+'/'+foreign['episode_id']+suffix,headers=auth).status_code == 404
    assert create(system,{'name':'Cold','severity':'mild','onset_at':'2026-01-02','previous_episode_id':foreign['episode_id']}).status_code == 404
    assert api.post(BASE,headers=auth,json={'name':'Cold','severity':'mild','onset_at':'2026-01-01'}).status_code == 422


def test_indexes_legacy_unchanged_and_browser_header(system):
    api,db,auth=system
    db.symptoms.insert_one({'patient_id':'SYN-A','name':'Synthetic legacy','verification_status':'unverified'})
    before=list(db.symptoms.find({}))
    create(system)
    migrate(db.symptom_episodes,True); migrate(db.symptom_episodes,True)
    indexes=db.symptom_episodes.index_information()
    assert indexes['episode_patient_id']['unique']
    assert 'episode_patient_status_updated' in indexes and 'episode_patient_updated' in indexes
    assert list(db.symptoms.find({})) == before
    r=api.options(BASE,headers={'Origin':'http://127.0.0.1:5173','Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'authorization,content-type,idempotency-key'})
    assert r.status_code == 200
    assert 'idempotency-key' in r.headers['access-control-allow-headers'].lower()
