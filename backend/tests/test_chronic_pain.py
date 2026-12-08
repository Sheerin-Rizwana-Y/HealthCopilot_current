from copy import deepcopy
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
import pytest
from bson import BSON
from test_symptom_episodes import system, headers, BASE, NOW
from test_profiles import accounts, login, ROLES
from app import symptom_episodes as episodes, symptom_schemas as schemas

SUMMARY = '/api/v1/patients/SYN-A/pain-summaries'

def pain(system, **changes):
    api, _, auth = system
    body = {'name':'Custom pain','category':'pain','occurrence_pattern':'prolonged',
        'body_location':'behind left ear','side':'left','onset_at':'2025-10-01',
        'severity':'moderate','pain_characteristics':'aching and custom sensation',
        'pain_triggers':'walking','relieving_factors':'rest','mobility_impact':'slower walking',
        'sleep_impact':'wakes occasionally','daily_activity_impact':'needs help shopping',
        'pain_pattern':'intermittent'}
    body.update(changes)
    r=api.post(BASE,headers=headers(auth),json=body)
    assert r.status_code == 201,r.text
    return r.json()

def advance(monkeypatch, days):
    monkeypatch.setattr(episodes,'utcnow',lambda:NOW+timedelta(days=days))
    monkeypatch.setattr(schemas,'utcnow',lambda:NOW+timedelta(days=days))

@pytest.mark.parametrize('pattern',['prolonged','recurring'])
def test_details_irregular_scores_and_duration(system,monkeypatch,pattern):
    api,db,auth=system
    row=pain(system,occurrence_pattern=pattern,pain_score=8)
    path=BASE+'/'+row['episode_id']
    advance(monkeypatch,10)
    r=api.post(path+'/observations',headers=headers(auth),json={'expected_version':1,'notes':'No new score','pain_triggers':'stairs'})
    assert r.status_code==200
    advance(monkeypatch,25)
    r=api.post(path+'/observations',headers=headers(auth),json={'expected_version':2,'pain_score':4,'status':'improving','pain_pattern':'continuous'})
    assert r.status_code==200
    advance(monkeypatch,26)
    r=api.post(path+'/observations',headers=headers(auth),json={'expected_version':3,'pain_score':None,'notes':'Not assessed'})
    assert r.status_code==200
    result=api.get(SUMMARY+'/'+row['episode_id'],headers=auth).json()
    assert result['observation_count']==4 and result['score_count']==2
    assert [p['pain_score'] for p in result['score_history']]==[8,4]
    assert result['first_score']==8 and result['latest_score']==4
    assert result['minimum_score']==4 and result['maximum_score']==8 and result['average_score']==6
    assert result['latest_score_at'].startswith('2026-02-04')
    assert result['episode']['pain_score'] is None
    assert result['episode']['body_location']=='behind left ear'
    assert result['episode']['pain_triggers']=='stairs'
    assert result['episode']['duration_seconds']>100*86400
    history=api.get(path+'/observations',headers=auth).json()
    assert history[0]['pain_triggers']=='walking' and history[1]['pain_triggers']=='stairs'
    assert 'pain_score' not in history[1]['reported_fields']
    assert len(api.get(SUMMARY,headers=auth).json())==1
    for days in (7,30,90):
        filtered=api.get(SUMMARY+'/'+row['episode_id'],params={'days':days},headers=auth)
        assert filtered.status_code==200,filtered.text
        assert filtered.json()['score_count']==(1 if days==7 else 2)
    filtered=api.get(SUMMARY+'/'+row['episode_id'],params={'start':'2026-01-20','end':'2026-01-20'},headers=auth).json()
    assert filtered['observation_count']==1 and filtered['average_score'] is None
    resolved=api.post(path+'/resolve',headers=headers(auth),json={'expected_version':4,'notes':'Resolved'})
    assert resolved.status_code==200
    duration=resolved.json()['duration_seconds']
    advance(monkeypatch,30)
    assert api.get(SUMMARY,headers=auth).json()==[]
    old=api.get(SUMMARY,params={'status':'resolved'},headers=auth).json()[0]
    assert old['episode']['duration_seconds']==duration
    recurrent=pain(system,occurrence_pattern='recurring',previous_episode_id=row['episode_id'],onset_at='2026-02-09T12:00:00Z')
    assert recurrent['previous_episode_id']==row['episode_id']


def test_missing_zero_legacy_and_window_validation(system):
    api,db,auth=system
    row=pain(system)
    path=SUMMARY+'/'+row['episode_id']
    result=api.get(path,headers=auth).json()
    assert result['score_count']==0 and result['average_score'] is None
    r=api.post(BASE+'/'+row['episode_id']+'/observations',headers=headers(auth),json={'expected_version':1,'pain_score':0})
    assert r.status_code==200
    assert api.get(path,headers=auth).json()['average_score']==0
    # Simulate untouched PR12 snapshots with no explicit-field provenance.
    db.symptom_episodes.update_one({'patient_id':'SYN-A','episode_id':row['episode_id']},{'$unset':{'observations.1.reported_fields':''}})
    result=api.get(path,headers=auth).json()
    assert result['legacy_ambiguous_score_count']==1 and result['score_count']==0
    for params in [{'days':8},{'days':7,'start':'2026-01-01'},{'start':'bad'},
        {'start':'2026-01-02','end':'2026-01-01'},{'end':'2026-01-01T12:00:00'}, {'limit':21}]:
        assert api.get(SUMMARY,params=params,headers=auth).status_code==422

@pytest.mark.parametrize('role',ROLES)
def test_roles_scope_and_revocation(system,role):
    api,db,_=system
    row=pain(system,pain_score=5); auth=login(api,role)
    for path in [SUMMARY,SUMMARY+'/'+row['episode_id']]:
        assert api.get(path,headers=auth).status_code==(200 if role in ROLES[:4] else 403)
        assert api.get(path.replace('SYN-A','SYN-B'),headers=auth).status_code==403
        assert api.get(path).status_code==401
    if role in ROLES[:4]:
        db.users.update_one({'role':role},{'$set':{'patient_ids':[]}})
        assert api.get(SUMMARY,headers=auth).status_code==403


def test_pain_nested_ownership_and_no_inferred_category(system):
    api,db,auth=system
    row=pain(system,category='other')
    assert api.get(SUMMARY,headers=auth).json()==[]
    assert api.get(SUMMARY+'/'+row['episode_id'],headers=auth).status_code==404
    db.users.update_one({'role':'caregiver'},{'$set':{'patient_ids':['SYN-A','SYN-B']}})
    db.symptom_episodes.update_one({'episode_id':row['episode_id']},{'$set':{'category':'pain','patient_id':'SYN-B'}})
    assert api.get(SUMMARY+'/'+row['episode_id'],headers=auth).status_code==404


def test_long_history_size_guard_and_atomic_retry(system,monkeypatch):
    api,db,auth=system
    row=pain(system,pain_score=6); path=BASE+'/'+row['episode_id']
    stored=db.symptom_episodes.find_one({'patient_id':'SYN-A','episode_id':row['episode_id']})
    history=[]
    for i in range(1100):
        event=deepcopy(stored['observations'][0]);event.update(version=i+1,observation_id=str(i),command_key='synthetic-'+str(i))
        history.append(event)
    db.symptom_episodes.update_one({'_id':stored['_id']},{'$set':{'observations':history,'version':1100}})
    body={'expected_version':1100,'pain_score':7,'notes':'Worse'}
    with ThreadPoolExecutor(max_workers=3) as pool:
        results=list(pool.map(lambda _:api.post(path+'/observations',headers=headers(auth,'repeat-pain-key'),json=body),range(3)))
    assert all(r.status_code==200 for r in results)
    stored=db.symptom_episodes.find_one({'_id':stored['_id']})
    assert len(stored['observations'])==1101 and stored['observations'][:1100]==history
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda n:api.post(path+'/observations',headers=headers(auth),json={'expected_version':1101,'notes':str(n)}),range(2)))
    assert sorted(r.status_code for r in results)==[200,409]
    stored=db.symptom_episodes.find_one({'_id':stored['_id']}); before=deepcopy(stored)
    monkeypatch.setattr(episodes,'MAX_HISTORY_BYTES',len(BSON.encode(stored))+episodes.RESOLUTION_RESERVE_BYTES)
    assert api.post(path+'/observations',headers=headers(auth),json={'expected_version':1102,'notes':'More'}).status_code==409
    assert db.symptom_episodes.find_one({'_id':stored['_id']})==before
    assert api.post(path+'/resolve',headers=headers(auth),json={'expected_version':1102,'notes':'Resolved'}).status_code==200

@pytest.mark.parametrize('fields',[{'pain_pattern':'daily'},{'pain_characteristics':'x'*501},{'mobility_impact':3}])
def test_pain_field_validation(system,fields):
    api,_,auth=system
    body={'name':'Pain','category':'pain','severity':'mild','onset_at':'2026-01-01',**fields}
    assert api.post(BASE,headers=headers(auth),json=body).status_code==422
