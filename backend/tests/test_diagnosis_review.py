"""PR16: real authentication, synthetic disposable MongoDB, no startup hooks."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import uuid
import pytest
from bson import BSON
from test_profiles import accounts, login, ROLES
from app import diagnosis_review as review
from app.migrate_diagnoses import migrate

BASE = '/api/v1/patients/SYN-A'
CONDITIONS = BASE + '/medical-conditions'
NOTES = BASE + '/clinical-notes'

@pytest.fixture
def system(accounts, monkeypatch):
    api, db = accounts
    monkeypatch.setattr(review, 'db', db)
    migrate(db, True)
    return api, db, {role: login(api, role) for role in ROLES}


def headers(auth, key=None):
    return {**auth, 'Idempotency-Key': key or uuid.uuid4().hex}


def report(system, **fields):
    api, _, auth = system
    response = api.post(CONDITIONS, headers=headers(auth['patient']), json={'name': 'Synthetic condition', **fields})
    assert response.status_code == 201, response.text
    return response.json()


def action(system, row, action, **fields):
    api, _, auth = system
    return api.post(CONDITIONS + '/' + row['condition_id'] + '/review', headers=headers(auth['doctor']),
        json={'expected_version': row['version'], 'action': action, **fields})


def test_report_clarify_correct_confirm_history(system):
    api, db, auth = system
    row = report(system, name='Previous surgery', medical_history='Synthetic personal history', reported_onset_date='2020-01-01')
    path = CONDITIONS + '/' + row['condition_id']
    original = deepcopy(row)
    assert row['verification_status'] == 'pending_review' and row['clinical_status'] == 'unknown'
    assert row['reporter_role'] == 'patient' and row['source'] == 'patient_self_report'
    r = action(system, row, 'request_clarification', reason='Which procedure?')
    assert r.status_code == 200
    assert r.json()['verification_status'] == 'needs_clarification'
    body = {'expected_version': 2, 'response': 'Synthetic clarification'}
    r = api.post(path + '/clarifications', headers=headers(auth['patient'], 'clarify-key'), json=body)
    assert r.status_code == 200 and r.json()['verification_status'] == 'pending_review'
    assert api.post(path + '/clarifications', headers=headers(auth['patient'], 'clarify-key'), json=body).status_code == 200
    assert action(system, r.json(), 'correct', reason='Corrected procedure name', correction={'name': 'Synthetic corrected surgery'}).status_code == 200
    final = api.get(path, headers=auth['patient']).json()
    assert final['verification_status'] == 'confirmed' and final['original_report'] == original['original_report']
    events = api.get(path + '/history', headers=auth['patient']).json()
    assert [e['action'] for e in events] == ['self_report', 'request_clarification', 'clarification_response', 'correct']
    assert events[0]['snapshot'] == original
    assert events[1]['actor'] == 'doctor@example.invalid' and events[2]['actor_role'] == 'patient'
    assert events[2]['reason'] == 'Synthetic clarification'
    assert not {'command_key', 'fingerprint'} & events[0].keys()
    assert len(api.get(path + '/history?offset=1&limit=2', headers=auth['doctor']).json()) == 2
    assert len(api.get(CONDITIONS + '?verification_status=confirmed', headers=auth['doctor']).json()) == 1
    assert api.get(CONDITIONS + '?verification_status=pending_review', headers=auth['doctor']).json() == []
    assert db.monitoring_configurations.count_documents({}) == db.medications.count_documents({}) == 0


def test_confirm_reject_status_and_invalid_transitions(system):
    api, _, auth = system
    row = report(system)
    path = CONDITIONS + '/' + row['condition_id']
    assert api.post(path + '/clinical-status', headers=headers(auth['doctor']), json={'expected_version': 1, 'clinical_status': 'resolved', 'reason': 'Synthetic'}).status_code == 409
    assert api.post(path + '/clarifications', headers=headers(auth['patient']), json={'expected_version': 1, 'response': 'Unrequested'}).status_code == 409
    r = action(system, row, 'confirm')
    assert r.status_code == 200
    row = r.json()
    assert action(system, row, 'confirm').status_code == 409
    assert action(system, row, 'request_clarification', reason='No').status_code == 409
    for status in ['active', 'in_remission', 'resolved', 'unknown']:
        r = api.post(path + '/clinical-status', headers=headers(auth['doctor']), json={'expected_version': row['version'], 'clinical_status': status, 'reason': 'Synthetic status decision'})
        assert r.status_code == 200, r.text
        row = r.json()
    r = action(system, row, 'reject', reason='Retracted inaccurate diagnosis')
    assert r.status_code == 200 and r.json()['clinical_status'] == 'unknown'
    assert action(system, r.json(), 'confirm').status_code == 409
    r = action(system, r.json(), 'correct', reason='New evidence', correction={'name': 'Different condition'})
    assert r.status_code == 200 and r.json()['verification_status'] == 'confirmed'
    assert len(api.get(path + '/history', headers=auth['doctor']).json()) == 8


def test_independent_diagnosis_and_references(system):
    api, db, auth = system
    db.symptom_episodes.insert_one({'patient_id': 'SYN-A', 'episode_id': 'episode-a', 'version': 2, 'observations': [{'version': 1}, {'version': 2}]})
    db.monitoring_configurations.insert_one({'patient_id': 'SYN-A', 'configuration_id': 'config-a', 'version': 1, 'history': [{'version': 1}]})
    db.periodic_measurements.insert_one({'patient_id': 'SYN-A', 'measurement_id': 'measurement-a'})
    db.reports.insert_one({'patient_id': 'SYN-A', 'report_id': 'report-a'})
    legacy = db.history.insert_one({'patient_id': 'SYN-A', 'name': 'Legacy', 'verification_status': 'unverified'}).inserted_id
    old = report(system)
    refs = [{'kind': k, 'record_id': identity} for k, identity in [('symptom_episode', 'episode-a'),
        ('monitoring_configuration', 'config-a'), ('measurement', 'measurement-a'), ('report', 'report-a'),
        ('legacy_history', str(legacy)), ('condition', old['condition_id'])]]
    refs[0]['version'] = 1
    body = {'name': 'Synthetic thyroid disorder', 'reason': 'Doctor assessment', 'clinical_status': 'active', 'references': refs}
    r = api.post(BASE + '/diagnoses', headers=headers(auth['doctor'], 'diagnosis-key'), json=body)
    assert r.status_code == 201, r.text
    row = r.json()
    assert row['verification_status'] == 'confirmed' and row['source'] == 'doctor_diagnosis'
    assert row['references'][0]['version'] == 1 and row['references'][1]['version'] == 1
    assert action(system, row, 'reject', reason='Synthetic retraction').status_code == 200
    row = api.get(CONDITIONS + '/' + row['condition_id'], headers=auth['doctor']).json()
    assert action(system, row, 'request_clarification', reason='Cannot ask patient to explain doctor diagnosis').status_code == 409
    assert db.history.find_one({'_id': legacy})['verification_status'] == 'unverified'


@pytest.mark.parametrize('kind,collection,field', [('symptom_episode','symptom_episodes','episode_id'),
    ('monitoring_configuration','monitoring_configurations','configuration_id'), ('measurement','periodic_measurements','measurement_id'),
    ('report','reports','report_id'), ('legacy_history','history','_id'), ('condition','medical_conditions','condition_id')])
def test_foreign_references_all_mutations(system, kind, collection, field):
    api, db, auth = system
    record = {'patient_id': 'SYN-B', 'version': 1}
    if field != '_id': record[field] = 'foreign-id'
    inserted = db[collection].insert_one(record)
    ref = {'kind': kind, 'record_id': str(inserted.inserted_id) if field == '_id' else 'foreign-id'}
    row = report(system)
    assert action(system, row, 'confirm', references=[ref]).status_code == 422
    assert api.post(BASE + '/diagnoses', headers=headers(auth['doctor']), json={'name': 'Test', 'reason': 'Test', 'references': [ref]}).status_code == 422
    assert api.post(NOTES, headers=headers(auth['doctor']), json={'category': 'observation', 'text': 'Test', 'references': [ref]}).status_code == 422
    assert api.get(CONDITIONS + '/' + row['condition_id'], headers=auth['doctor']).json()['version'] == 1


@pytest.mark.parametrize('role', ROLES)
def test_all_roles_and_revocation(system, role):
    api, db, auths = system
    auth = auths[role]
    row = report(system)
    path = CONDITIONS + '/' + row['condition_id']
    for target in [CONDITIONS, path, path + '/history', NOTES]:
        assert api.get(target, headers=auth).status_code == (200 if role in ROLES[:4] else 403)
        assert api.get(target.replace('SYN-A', 'SYN-B'), headers=auth).status_code == 403
        assert api.get(target).status_code == 401
    writes = [(CONDITIONS, {'name': 'Other'}, 'patient'), (BASE + '/diagnoses', {'name': 'Diagnosis', 'reason': 'Assessment'}, 'doctor'),
        (path + '/review', {'expected_version': 1, 'action': 'confirm'}, 'doctor'),
        (NOTES, {'category': 'follow_up', 'text': 'Instructions'}, 'doctor')]
    for target, body, permitted in writes:
        r = api.post(target, headers=headers(auth), json=body)
        expected = (201 if target in [CONDITIONS, BASE + '/diagnoses', NOTES] else 200) if role == permitted else 403
        assert r.status_code == expected, r.text
    if role != 'doctor':
        assert api.post(path + '/clinical-status', headers=headers(auth), json={'expected_version': 1, 'clinical_status': 'active', 'reason': 'Test'}).status_code == 403
    assert api.post(path + '/clarifications', headers=headers(auth), json={'expected_version': 1, 'response': 'Test'}).status_code == (409 if role == 'patient' else 403)
    db.users.update_one({'role': role}, {'$set': {'patient_ids': []}})
    assert api.get(path, headers=auth).status_code == 403
    assert api.post(CONDITIONS, headers=headers(auth), json={'name': 'Revoked'}).status_code == 403
    db.users.update_one({'role': role}, {'$set': {'is_active': False}})
    assert api.get(path, headers=auth).status_code == 401


@pytest.mark.parametrize('visibility,readers', [('author_only', ['doctor']), ('patient', ['patient', 'doctor']), ('care_team', ROLES[:4])])
def test_note_visibility_amendments_and_history(system, visibility, readers):
    api, db, auth = system
    body = {'category': 'diagnosis_review', 'text': 'Original clinical note', 'visibility': visibility}
    r = api.post(NOTES, headers=headers(auth['doctor'], 'note-create'), json=body)
    assert r.status_code == 201
    row = r.json(); path = NOTES + '/' + row['note_id']
    assert api.post(NOTES, headers=headers(auth['doctor'], 'note-create'), json=body).json() == row
    amendment = {**body, 'text': 'Amended clinical note', 'expected_version': 1, 'reason': 'Correct wording'}
    assert api.post(path + '/amendments', headers=headers(auth['doctor'], 'note-amend'), json=amendment).status_code == 200
    assert api.post(path + '/amendments', headers=headers(auth['doctor'], 'note-amend'), json=amendment).status_code == 200
    for role in ROLES:
        for suffix in ['', '/history']:
            assert api.get(path + suffix, headers=auth[role]).status_code == (200 if role in readers else 403 if role in ['admin', 'technician'] else 404)
        r = api.get(NOTES, headers=auth[role])
        if role in ROLES[:4]: assert len(r.json()) == (1 if role in readers else 0)
        if role != 'doctor': assert api.post(path + '/amendments', headers=headers(auth[role]), json=amendment).status_code == 403
    events = api.get(path + '/history', headers=auth['doctor']).json()
    assert events[0]['snapshot']['text'] == body['text'] and len(events) == 2
    amendment.update(expected_version=2, visibility='patient' if visibility != 'patient' else 'care_team')
    assert api.post(path + '/amendments', headers=headers(auth['doctor']), json=amendment).status_code == 422
    doctor = db.users.find_one({'role': 'doctor'}); doctor.pop('_id'); doctor.update(username='other@example.invalid', email='other@example.invalid')
    db.users.insert_one(doctor)
    from app.auth import create_access_token
    other = {'Authorization': 'Bearer ' + create_access_token('other@example.invalid')}
    assert api.get(path, headers=other).status_code == (404 if visibility == 'author_only' else 200)
    assert api.post(path + '/amendments', headers=headers(other), json=amendment).status_code == (404 if visibility == 'author_only' else 403)
    db.users.update_one({'username': 'doctor@example.invalid'}, {'$set': {'patient_ids': []}})
    assert api.get(path, headers=auth['doctor']).status_code == 403


def test_concurrent_creates_updates_retry_and_capacity(system, monkeypatch):
    api, db, auth = system
    def create(_): return api.post(CONDITIONS, headers=headers(auth['patient'], 'same-create'), json={'name': 'Concurrent'})
    with ThreadPoolExecutor(max_workers=3) as pool: results = list(pool.map(create, range(3)))
    assert all(r.status_code == 201 for r in results) and db.medical_conditions.count_documents({}) == 1
    row = results[0].json(); path = CONDITIONS + '/' + row['condition_id']
    assert api.post(CONDITIONS, headers=headers(auth['patient'], 'same-create'), json={'name': 'Different'}).status_code == 409
    def update(n): return api.post(path + '/review', headers=headers(auth['doctor']), json={'expected_version': 1, 'action': 'confirm' if n == 0 else 'reject', 'reason': 'Synthetic'})
    with ThreadPoolExecutor(max_workers=2) as pool: results = list(pool.map(update, range(2)))
    assert sorted(r.status_code for r in results) == [200, 409]
    before = db.medical_conditions.find_one({'_id': row['condition_id']})
    assert len(before['history']) == 2
    monkeypatch.setattr(review, 'MAX_BYTES', len(BSON.encode(before)))
    assert api.post(path + '/review', headers=headers(auth['doctor']), json={'expected_version': 2, 'action': 'correct', 'reason': 'Change', 'correction': {'name': 'New'}}).status_code == 409
    assert db.medical_conditions.find_one({'_id': row['condition_id']}) == before
    monkeypatch.setattr(review, 'MAX_BYTES', 15 * 1024 * 1024)
    body = {'expected_version': 2, 'action': 'correct', 'reason': 'Change', 'correction': {'name': 'New'}}
    def retry(_): return api.post(path + '/review', headers=headers(auth['doctor'], 'same-review'), json=body)
    with ThreadPoolExecutor(max_workers=2) as pool: results = list(pool.map(retry, range(2)))
    assert all(r.status_code == 200 for r in results)
    assert db.medical_conditions.find_one({'_id': row['condition_id']})['version'] == 3
    body['reason'] = 'Changed'
    assert api.post(path + '/review', headers=headers(auth['doctor'], 'same-review'), json=body).status_code == 409


def test_validation_legacy_ownership_and_no_destructive_api(system):
    api, db, auth = system
    old = {'patient_id': 'SYN-A', 'name': 'Legacy diagnosis', 'category': 'diagnosis', 'details': 'Preserve', 'created_by': 'unknown'}
    db.history.insert_one(old)
    before = deepcopy(db.history.find_one({}))
    assert api.get(BASE + '/history', headers=auth['patient']).status_code == 200
    assert api.get(CONDITIONS, headers=auth['doctor']).json() == []
    for fields in [{'name': ' '}, {'name': 'x', 'verification_status': 'confirmed'}, {'name': 'x', 'reported_onset_date': '2099-01-01'}, {'name': 'x', 'reported_by': 'doctor'}, {'name': 'x', 'clinical_status': 'resolved'}]:
        assert api.post(CONDITIONS, headers=headers(auth['patient']), json=fields).status_code == 422
    row = report(system); path = CONDITIONS + '/' + row['condition_id']
    for body in [{'expected_version': 1, 'action': 'reject'}, {'expected_version': 1, 'action': 'correct', 'reason': 'Reason'},
        {'expected_version': True, 'action': 'confirm'}, {'expected_version': 1, 'action': 'request_clarification', 'reason': ' '},
        {'expected_version': 1, 'action': 'confirm', 'correction': {'name': 'X'}}]:
        assert api.post(path + '/review', headers=headers(auth['doctor']), json=body).status_code == 422
    assert api.delete(path, headers=auth['doctor']).status_code == 405
    assert db.history.find_one({}) == before
    db.users.update_one({'role': 'doctor'}, {'$set': {'patient_ids': ['SYN-A', 'SYN-B']}})
    assert api.get(path.replace('SYN-A', 'SYN-B'), headers=auth['doctor']).status_code == 404
    db.patients.update_one({'patient_id': 'SYN-A'}, {'$set': {'owner_username': 'someone-else'}})
    assert api.post(CONDITIONS, headers=headers(auth['patient']), json={'name': 'Wrong owner'}).status_code == 403


def test_note_concurrency_capacity_and_reference_validation(system, monkeypatch):
    api, db, auth = system
    body = {'category': 'observation', 'text': 'Synthetic original'}
    def create(_): return api.post(NOTES, headers=headers(auth['doctor'], 'parallel-notes'), json=body)
    with ThreadPoolExecutor(max_workers=2) as pool: results = list(pool.map(create, range(2)))
    assert all(r.status_code == 201 for r in results) and db.clinical_notes.count_documents({}) == 1
    row = results[0].json(); path = NOTES + '/' + row['note_id']
    def amend(n): return api.post(path + '/amendments', headers=headers(auth['doctor']), json={**body, 'text': 'Amended ' + str(n), 'expected_version': 1, 'reason': 'Correction'})
    with ThreadPoolExecutor(max_workers=2) as pool: results = list(pool.map(amend, range(2)))
    assert sorted(r.status_code for r in results) == [200, 409]
    before = db.clinical_notes.find_one({})
    monkeypatch.setattr(review, 'MAX_BYTES', len(BSON.encode(before)))
    amendment = {**body, 'text': 'More', 'expected_version': 2, 'reason': 'Correction'}
    assert api.post(path + '/amendments', headers=headers(auth['doctor']), json=amendment).status_code == 409
    assert db.clinical_notes.find_one({}) == before
    monkeypatch.setattr(review, 'MAX_BYTES', 15 * 1024 * 1024)
    db.reports.insert_one({'patient_id': 'SYN-B', 'report_id': 'foreign-note-ref'})
    amendment['references'] = [{'kind': 'report', 'record_id': 'foreign-note-ref'}]
    assert api.post(path + '/amendments', headers=headers(auth['doctor']), json=amendment).status_code == 422
    assert api.delete(path, headers=auth['doctor']).status_code == 405
    for refs in [[{'kind': 'legacy_history', 'record_id': 'not-object-id'}],
        [{'kind': 'report', 'record_id': 'missing'}]]:
        assert api.post(NOTES, headers=headers(auth['doctor']), json={**body, 'references': refs}).status_code == 422
    db.symptom_episodes.insert_one({'patient_id': 'SYN-A', 'episode_id': 'pinned', 'version': 1, 'observations': [{'version': 1}]})
    assert api.post(NOTES, headers=headers(auth['doctor']), json={**body, 'references': [{'kind': 'symptom_episode', 'record_id': 'pinned', 'version': 2}]}).status_code == 422
    db.reports.insert_one({'patient_id': 'SYN-A', 'report_id': 'unversioned'})
    assert api.post(NOTES, headers=headers(auth['doctor']), json={**body, 'references': [{'kind': 'report', 'record_id': 'unversioned', 'version': 1}]}).status_code == 422
    assert db.clinical_notes.find_one({}) == before


def test_note_defaults_required_reason_and_conflicts(system):
    api, db, auth = system
    body = {'category': 'treatment_recommendation', 'text': 'Synthetic recommendation'}
    r = api.post(NOTES, headers=headers(auth['doctor'], 'note-default'), json=body)
    assert r.status_code == 201 and r.json()['visibility'] == 'author_only'
    path = NOTES + '/' + r.json()['note_id']
    assert api.post(NOTES, headers=headers(auth['doctor'], 'note-default'), json={**body, 'text': 'Different'}).status_code == 409
    for patch in [{'reason': ' '}, {'expected_version': True}, {'visibility': 'everyone'}, {'text': ' '}, {'author': 'someone'}]:
        amendment = {**body, 'expected_version': 1, 'reason': 'Synthetic reason', **patch}
        assert api.post(path + '/amendments', headers=headers(auth['doctor']), json=amendment).status_code == 422
    assert api.post(NOTES, headers=auth['doctor'], json=body).status_code == 422
    assert api.get(NOTES + '?limit=201', headers=auth['doctor']).status_code == 422
    # No clinical text or patient identifiers enter the existing security audit.
    logs = list(db.admin_audit_logs.find({}))
    assert 'Synthetic recommendation' not in str(logs) and 'SYN-A' not in str(logs)
