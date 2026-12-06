"""PR05: real authentication and synthetic disposable MongoDB only."""
import pytest
from fastapi.routing import APIRoute
from test_profiles import accounts, login, ROLES, form
from app import main
from app.permissions import ENDPOINT_PERMISSIONS, PUBLIC_ENDPOINTS
from app.config import settings
from app.migrate_reports import migrate
from test_reports import pdf_bytes

READ_PATHS = ['', '/dashboard', '/vitals', '/alerts', '/symptoms', '/history', '/medications',
    '/medication-events', '/emergency', '/emergency-events', '/emergency-contacts', '/reports']

@pytest.mark.parametrize('role', ROLES)
def test_reads_and_cross_patient(accounts, role):
    api, db = accounts
    auth = login(api, role)
    for path in READ_PATHS:
        r = api.get('/api/v1/patients/SYN-A' + path, headers=auth)
        assert r.status_code == (200 if role in ROLES[:4] else 403), (role, path, r.text)
        assert r.headers['cache-control'] == 'no-store'
        assert api.get('/api/v1/patients/SYN-FOREIGN' + path, headers=auth).status_code == 403
    rows = api.get('/api/v1/patients', headers=auth).json()
    assert len(rows) == (3 if role == 'admin' else 0 if role == 'technician' else 1)
    assert all('owner_username' not in row for row in rows)
    assert api.get('/api/v1/system/status',headers=auth).status_code == (200 if role in ['admin','technician'] else 403)
    assert api.get('/api/v1/admin/audit',headers=auth).status_code == (200 if role == 'admin' else 403)

@pytest.mark.parametrize('role', ROLES)
def test_write_matrix(accounts, role, monkeypatch):
    api, db = accounts
    auth = login(api,role)
    monkeypatch.setattr(main,'on_reading',lambda *args: None)
    cases = [('/vitals', {'heart_rate_bpm':80,'source':'esp32'}, ['caregiver','doctor']),
        ('/symptoms', {'name':'Synthetic observation','severity':'mild'}, ['patient','caregiver','doctor']),
        ('/history', {'category':'condition','name':'Synthetic history'}, ['patient','caregiver','doctor']),
        ('/medications', {'name':'Synthetic medication'}, ['patient','family_member','doctor'])]
    for path, body, roles in cases:
        r = api.post('/api/v1/patients/SYN-A'+path,headers=auth,json=body)
        assert r.status_code == (201 if role in roles else 403), (role,path,r.text)
    assert api.put('/api/v1/patients/SYN-A/emergency-contacts',headers=auth,json={'contacts':[]}).status_code == (200 if role == 'patient' else 403)
    med = db.medications.insert_one({'patient_id':'SYN-A','verification_status':'doctor_confirmed'})
    r = api.post(f'/api/v1/patients/SYN-A/medications/{med.inserted_id}/events',headers=auth,json={'event':'dose_marked_taken'})
    assert r.status_code == (201 if role == 'caregiver' else 403)
    assert db.medications.find_one({'_id':med.inserted_id})['verification_status'] == 'doctor_confirmed'
    assert api.post('/api/v1/patients/SYN-A/history',headers=auth,json={'category':'diagnosis','name':'Synthetic'}).status_code == (201 if role == 'doctor' else 403)
    assert all(row['verification_status'] == 'unverified' for row in db.history.find({}))
    assert all(row['source'] == 'caregiver_manual' for row in db.vitals.find({}))

@pytest.mark.parametrize('role', ROLES)
def test_reports_real_auth(accounts, role, tmp_path, monkeypatch):
    api, db = accounts
    monkeypatch.setattr(settings,'upload_dir',tmp_path / 'uploads')
    # Disposable synthetic records use multiple IDs; production demo-only gate remains unchanged.
    monkeypatch.setattr(settings,'allow_real_report_uploads',True)
    migrate(db.reports,apply=True)
    caregiver = login(api,'caregiver')
    def upload(auth):
        return api.post('/api/v1/patients/SYN-A/reports',headers=auth,files={'file':('synthetic.pdf',pdf_bytes(),'application/pdf')})
    r = upload(caregiver)
    assert r.status_code == 201
    rid = r.json()['report']['report_id']
    auth = login(api,role)
    for suffix in ['', '/view', '/download']:
        assert api.get(f'/api/v1/patients/SYN-A/reports/{rid}'+suffix,headers=auth).status_code == (200 if role in ROLES[:4] else 403)
        assert api.get(f'/api/v1/patients/SYN-B/reports/{rid}'+suffix,headers=auth).status_code == 403
    assert upload(auth).status_code == (201 if role in ROLES[:4] else 403)
    db.users.update_one({'role':'caregiver'},{'$set':{'patient_ids':['SYN-A','SYN-B']}})
    assert api.get(f'/api/v1/patients/SYN-B/reports/{rid}/download',headers=caregiver).status_code == 404


def test_ownership_revocation_status_and_multiple(accounts):
    api, db = accounts
    auth = login(api)
    db.users.update_one({'role':'patient'},{'$set':{'patient_ids':['SYN-A','SYN-B']}})
    assert api.get('/api/v1/patients/SYN-B/history',headers=auth).status_code == 403
    assert len(api.get('/api/v1/profile/links',headers=auth).json()['patients']) == 1
    db.patients.update_one({'patient_id':'SYN-A'},{'$unset':{'owner_username':''}})
    assert api.get('/api/v1/patients/SYN-A',headers=auth).status_code == 403
    auth = login(api,'caregiver')
    db.users.update_one({'role':'caregiver'},{'$set':{'patient_ids':['SYN-A','SYN-B']}})
    assert len(api.get('/api/v1/patients',headers=auth).json()) == 2
    db.users.update_one({'role':'caregiver'},{'$set':{'patient_ids':['SYN-B']}})
    assert api.get('/api/v1/patients/SYN-A/history',headers=auth).status_code == 403
    assert api.get('/api/v1/patients/SYN-B/history',headers=auth).status_code == 200
    for update in [{'$set':{'is_active':False}}, {'$unset':{'is_active':''}},
        {'$set':{'is_active':True,'approval_status':'pending'}}, {'$set':{'approval_status':'active','role':'unknown'}}]:
        db.users.update_one({'username':'caregiver@example.invalid'},update)
        assert api.get('/api/v1/profile',headers=auth).status_code == 401


def test_escalation_and_audit_privacy(accounts, caplog):
    api, db = accounts
    admin = login(api,'admin')
    for role in ROLES:
        auth = login(api,role)
        assert api.patch('/api/v1/profile',headers=auth,json=form(role='admin')).status_code == 422
        if role != 'admin':
            assert api.patch('/api/v1/admin/users/patient@example.invalid',headers=auth,json={'is_active':False}).status_code == 403
            assert api.post('/api/v1/admin/users/invite',headers=auth,json={'full_name':'Synthetic tech','email':'new@example.invalid','role':'technician'}).status_code == 403
    assert api.patch('/api/v1/admin/users/admin@example.invalid',headers=admin,json={'is_active':False}).status_code == 409
    assert api.patch('/api/v1/admin/users/patient@example.invalid',headers=admin,json={'patient_ids':['SYN-FOREIGN']}).status_code == 409
    assert api.patch('/api/v1/admin/users/patient@example.invalid',headers=admin,json={'role':'doctor'}).status_code == 409
    r = api.post('/api/v1/auth/login',json={'username':'x','password':'PrivateSyntheticPassword'})
    assert 'PrivateSyntheticPassword' not in r.text
    audit = api.get('/api/v1/admin/audit',headers=admin).json()
    assert audit and all(set(row) <= {'actor','action','created_at','outcome'} for row in audit)
    assert 'SYN-FOREIGN' not in str(audit) and 'password_hash' not in str(audit)
    assert 'SYN-FOREIGN' not in caplog.text


def test_nested_ids_and_rag(accounts, monkeypatch):
    api, db = accounts
    doctor = login(api,'doctor')
    db.users.update_one({'role':'doctor'},{'$set':{'patient_ids':['SYN-A','SYN-B']}})
    alert = db.alerts.insert_one({'patient_id':'SYN-B','acknowledged':False})
    med = db.medications.insert_one({'patient_id':'SYN-B','name':'Synthetic'})
    assert api.post(f'/api/v1/patients/SYN-A/alerts/{alert.inserted_id}/acknowledge',headers=doctor).status_code == 404
    assert api.post(f'/api/v1/patients/SYN-A/medications/{med.inserted_id}/events',headers=login(api,'caregiver'),json={'event':'dose_marked_taken'}).status_code == 404
    db.emergency_events.insert_one({'patient_id':'SYN-B','event_id':'foreign-event','status':'active'})
    assert api.post('/api/v1/patients/SYN-A/emergency-events/foreign-event/acknowledge',headers=doctor).status_code == 404
    calls=[]
    monkeypatch.setattr(main,'answer_question',lambda **kwargs: calls.append(kwargs['patient_id']) or {'answer':'Synthetic only'})
    for role in ROLES:
        auth=login(api,role)
        assert api.post('/api/v1/patients/SYN-A/explain',headers=auth,json={'question':'Synthetic question'}).status_code == (200 if role in ROLES[:4] else 403)
        assert api.post('/api/v1/patients/SYN-FOREIGN/explain',headers=auth,json={'question':'Synthetic question'}).status_code == 403
    assert calls == ['SYN-A']*4


def test_route_coverage_and_default_deny(accounts):
    for route in main.app.routes:
        if isinstance(route,APIRoute):
            assert route.name in ENDPOINT_PERMISSIONS or route.name in PUBLIC_ENDPOINTS, route.name
    api, db = accounts
    @main.app.get('/api/v1/pr05-test-unregistered')
    def unregistered_test_route():
        pytest.fail('Unregistered handler executed')
    try:
        assert api.get('/api/v1/pr05-test-unregistered',headers=login(api,'admin')).status_code == 403
        assert api.get('/api/v1/pr05-test-unregistered').status_code == 401
    finally:
        main.app.router.routes.pop()


def test_legacy_technician_identifiers_and_error_privacy(accounts, monkeypatch):
    api, db = accounts
    db.users.update_one({'role':'technician'},{'$set':{'patient_ids':['SYN-A']}})
    auth = login(api,'technician')
    assert api.get('/api/v1/auth/me',headers=auth).json()['patient_ids'] == []
    assert api.get('/api/v1/profile/links',headers=auth).json()['patients'] == []
    auth = login(api,'doctor')
    def fail(**kwargs):
        raise RuntimeError('PRIVATE_MEDICAL_CONTENT_AND_PATH')
    monkeypatch.setattr(main,'answer_question',fail)
    r = api.post('/api/v1/patients/SYN-A/explain',headers=auth,json={'question':'Synthetic question'})
    assert r.status_code == 502 and 'PRIVATE_MEDICAL' not in r.text


def test_parallel_admin_deactivation_cannot_remove_all_admins(accounts):
    from concurrent.futures import ThreadPoolExecutor
    from app.auth import create_access_token
    api, db = accounts
    db.users.insert_one({'username':'second@example.invalid','email':'second@example.invalid','role':'admin','is_active':True})
    first = login(api,'admin')
    second = {'Authorization':'Bearer '+create_access_token('second@example.invalid')}
    def deactivate(pair):
        auth, target = pair
        return api.patch('/api/v1/admin/users/'+target,headers=auth,json={'is_active':False}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(deactivate,[(first,'second@example.invalid'),(second,'admin@example.invalid')])) == [409,409]
    assert db.users.count_documents({'role':'admin','is_active':True}) == 2
