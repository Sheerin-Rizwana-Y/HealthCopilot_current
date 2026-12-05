"""PR04 integration tests: real authentication, disposable synthetic MongoDB only."""
import os
import uuid
import jwt
from datetime import date, datetime, timezone
from urllib.parse import urlparse, parse_qs

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pymongo import MongoClient

from app import main, dependencies, profiles
from app.auth import hash_password, create_access_token
from app.config import settings
from app.services import account_invitations, emergency, notification_service
from app.services.contact_crypto import encrypt_phone, encrypt_value

ROLES = ['patient', 'caregiver', 'family_member', 'doctor', 'admin', 'technician']
PASSWORD = 'SyntheticPass123'
PHONE = '+919876543210'


@pytest.fixture
def accounts(monkeypatch):
    uri = os.getenv('LIFORA_TEST_MONGO_URI')
    if not uri:
        pytest.skip('Explicit disposable MongoDB URI required')
    client = MongoClient(uri, serverSelectionTimeoutMS=2000, tz_aware=True)
    client.admin.command('ping')
    name = 'lifora_pr04_test_' + uuid.uuid4().hex
    db = client[name]
    for module in [main, dependencies, profiles, account_invitations, emergency, notification_service]:
        monkeypatch.setattr(module, 'db', db)
    monkeypatch.setattr(settings, 'jwt_secret_key', 'synthetic-pr04-secret-' * 3)
    monkeypatch.setattr(settings, 'emergency_contact_encryption_key', Fernet.generate_key().decode())
    monkeypatch.setattr(account_invitations, 'send_invitation_email', lambda *args: False)
    db.users.create_index('username', unique=True)
    db.users.create_index('email', unique=True)
    db.patients.create_index('patient_id', unique=True)
    db.patient_contacts.create_index([('patient_id', 1), ('role', 1)], unique=True)
    db.invitations.create_index('token_hash', unique=True, sparse=True)
    hashed = hash_password(PASSWORD)
    for role in ROLES:
        db.users.insert_one({'username': role + '@example.invalid', 'email': role + '@example.invalid',
            'full_name': 'Synthetic ' + role, 'role': role, 'password_hash': hashed, 'is_active': True,
            'patient_ids': ['SYN-A'] if role in ROLES[:4] else [], 'created_at': datetime.now(timezone.utc),
            'phone_encrypted': encrypt_phone(PHONE), 'internal_secret': 'must-not-be-returned'})
    for pid in ['SYN-A', 'SYN-B', 'SYN-FOREIGN']:
        db.patients.insert_one({'patient_id': pid, 'display_name': 'Synthetic ' + pid, 'synthetic': True,
            'owner_username': 'patient@example.invalid' if pid == 'SYN-A' else 'foreign@example.invalid'})
    api = TestClient(main.app)  # Deliberately no lifespan/seed/startup hooks.
    try:
        yield api, db
    finally:
        api.close()
        client.drop_database(name)
        client.close()


def login(api, role='patient', password=PASSWORD):
    response = api.post('/api/v1/auth/login', json={'username': role + '@example.invalid', 'password': password})
    assert response.status_code == 200
    return {'Authorization': 'Bearer ' + response.json()['access_token']}


def form(**overrides):
    return {'full_name': 'Updated Synthetic', 'phone': '+91 98765-43210', 'date_of_birth': '1960-06-15',
            'gender': 'female', 'address': 'Synthetic test address', **overrides}


@pytest.mark.parametrize('role', ROLES)
def test_all_roles_get_edit_and_mandatory_phone(accounts, role):
    api, db = accounts
    auth = login(api, role)
    response = api.get('/api/v1/profile', headers=auth)
    assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
    p = response.json()
    assert p['role'] == role and p['user_id'] == role + '@example.invalid'
    assert not {'password_hash', 'internal_secret', 'token_version', 'phone_encrypted', '_id'} & p.keys()
    updated = api.patch('/api/v1/profile', headers=auth, json=form())
    assert updated.status_code == 200
    p = updated.json()
    assert p['phone'] == PHONE and p['date_of_birth'] == '1960-06-15'
    assert p['age'] == profiles.birth_and_age('1960-06-15')[1] and p['updated_at']
    for value in ['', '123', '9876543210', None]:
        assert api.patch('/api/v1/profile', headers=auth, json=form(phone=value)).status_code == 422
    no_phone = form(); no_phone.pop('phone')
    assert api.patch('/api/v1/profile', headers=auth, json=no_phone).status_code == 422
    stored = db.users.find_one({'role': role})
    assert stored['phone_encrypted'] != PHONE and 'age' not in stored and 'phone' not in stored
    audit = db.admin_audit_logs.find_one({'action': 'update_own_profile'})
    assert PHONE not in str(audit) and 'Synthetic test address' not in str(audit)


@pytest.mark.parametrize('extra', [ {'role': 'admin'}, {'user_id': 'another'}, {'username': 'another'},
    {'is_active': False}, {'patient_ids': ['SYN-FOREIGN']}, {'password_hash': 'bad'},
    {'email': 'invalid'}, {'email': 'doctor@example.invalid'}, {'age': 10}, {'token_version': 0} ])
def test_protected_fields_and_cross_user(accounts, extra):
    api, db = accounts
    auth = login(api, 'caregiver')
    assert api.patch('/api/v1/profile', headers=auth, json=form(**extra)).status_code == 422
    assert api.patch('/api/v1/profile/patient@example.invalid', headers=auth, json=form()).status_code == 404
    assert db.users.find_one({'role': 'patient'})['full_name'] == 'Synthetic patient'


def test_dates_optional_fields_legacy_and_professional_field(accounts):
    api, db = accounts
    auth = login(api)
    for value in ['2099-01-01', '2025-02-30', '1899-01-01', 'not-a-date']:
        assert api.patch('/api/v1/profile', headers=auth, json=form(date_of_birth=value)).status_code == 422
    assert profiles.birth_and_age('2000-06-15', date(2026, 6, 14))[1] == 25
    assert profiles.birth_and_age('2000-06-15', date(2026, 6, 15))[1] == 26
    assert profiles.birth_and_age('2000-02-29', date(2025, 3, 1))[1] == 25
    db.users.update_one({'role': 'patient'}, {'$unset': {'phone_encrypted': '', 'created_at': ''}})
    p = api.get('/api/v1/profile', headers=auth).json()
    assert p['phone'] is None and p['missing_required_fields'] == ['phone'] and p['age'] is None
    db.patients.update_one({'patient_id': 'SYN-A'}, {'$set': {'phone_encrypted': encrypt_phone(PHONE)}})
    assert api.get('/api/v1/profile', headers=auth).json()['phone'] == PHONE
    assert api.patch('/api/v1/profile', headers=auth, json=form(hospital_clinic='Test clinic')).status_code == 403
    response = api.patch('/api/v1/profile', headers=login(api, 'doctor'), json=form(hospital_clinic='Test clinic', date_of_birth=None))
    assert response.json()['hospital_clinic'] == 'Test clinic' and response.json()['age'] is None


def test_links_multiple_scoped_no_pending_or_orphans(accounts):
    api, db = accounts
    db.users.update_one({'role': 'caregiver'}, {'$set': {'patient_ids': ['SYN-A', 'SYN-B', 'SYN-B', 'MISSING']}})
    db.users.update_one({'role': 'doctor'}, {'$set': {'patient_ids': []}})
    db.patient_contacts.insert_one({'patient_id': 'SYN-A', 'role': 'doctor', 'email': 'doctor@example.invalid', 'link_status': 'invitation_pending'})
    db.history.insert_one({'patient_id': 'SYN-A', 'name': 'Fictional history', 'source': 'patient_entered', 'verification_status': 'self_reported'})
    db.history.insert_one({'patient_id': 'SYN-A', 'name': 'Fictional verified entry', 'source': 'doctor_entered', 'verification_status': 'doctor_confirmed'})
    db.emergency_contacts.insert_one({'patient_id': 'SYN-A', 'contact_id': 'synthetic-contact', 'priority': 1,
        'name_encrypted': encrypt_value('Synthetic contact'), 'phone_encrypted': encrypt_phone(PHONE)})
    caregiver = login(api, 'caregiver')
    rows = api.get('/api/v1/profile/links', headers=caregiver).json()['patients']
    assert [p['patient_id'] for p in rows] == ['SYN-A', 'SYN-B']
    assert rows[0]['emergency_contacts'][0]['phone'] == PHONE and 'medical_history' not in rows[0]
    assert api.get('/api/v1/patients/SYN-FOREIGN/history', headers=caregiver).status_code == 403
    assert api.put('/api/v1/patients/SYN-A/emergency-contacts', headers=caregiver, json={'contacts': []}).status_code == 403
    rows = api.get('/api/v1/profile/links', headers=login(api)).json()['patients']
    assert {u['role'] for u in rows[0]['accounts']} == {'caregiver', 'family_member'}
    assert {r['verification_status'] for r in rows[0]['medical_history']} == {'self_reported', 'doctor_confirmed'}
    assert db.emergency_contacts.count_documents({}) == 1
    assert api.get('/api/v1/profile/links', headers=login(api, 'technician')).json() == {'patients': []}
    # Even a legacy technician with patient IDs is denied medical access.
    db.users.update_one({'role': 'technician'}, {'$set': {'patient_ids': ['SYN-A']}})
    tech = login(api, 'technician')
    assert api.get('/api/v1/patients', headers=tech).json() == []
    assert api.get('/api/v1/patients/SYN-A/history', headers=tech).status_code == 403


def test_password_confirmation_current_and_all_session_revocation(accounts):
    api, db = accounts
    first, second = login(api), login(api)
    claims = jwt.decode(create_access_token('patient@example.invalid'), settings.jwt_secret_key, algorithms=['HS256'])
    claims.pop('ver')
    legacy = {'Authorization': 'Bearer ' + jwt.encode(claims, settings.jwt_secret_key, algorithm='HS256')}
    assert api.get('/api/v1/profile', headers=legacy).status_code == 200
    body = {'current_password': PASSWORD, 'new_password': 'ChangedSynthetic123', 'confirm_password': 'ChangedSynthetic123'}
    assert api.post('/api/v1/auth/change-password', headers=first, json={**body, 'current_password': 'wrong'}).status_code == 400
    assert api.post('/api/v1/auth/change-password', headers=first, json={**body, 'confirm_password': 'Mismatch123'}).status_code == 422
    for weak in ['onlylettersxxx', '123456789012', 'Short1']:
        assert api.post('/api/v1/auth/change-password', headers=first, json={**body, 'new_password': weak, 'confirm_password': weak}).status_code == 422
    missing = dict(body); missing.pop('confirm_password')
    assert api.post('/api/v1/auth/change-password', headers=first, json=missing).status_code == 422
    assert api.post('/api/v1/auth/change-password', headers=first, json=body).json()['reauthenticate']
    for auth in [first, second, legacy]:
        assert api.get('/api/v1/profile', headers=auth).status_code == 401
    assert api.post('/api/v1/auth/login', json={'username': 'patient@example.invalid', 'password': PASSWORD}).status_code == 401
    assert api.get('/api/v1/profile', headers=login(api, password='ChangedSynthetic123')).status_code == 200


def test_admin_technician_invitation_status_and_retention(accounts):
    api, db = accounts
    body = {'full_name': 'Synthetic New Tech', 'email': 'newtech@example.invalid', 'role': 'technician', 'patient_ids': []}
    for role in ROLES:
        if role != 'admin':
            assert api.post('/api/v1/admin/users/invite', headers=login(api, role), json=body).status_code == 403
    admin = login(api, 'admin')
    invitation = api.post('/api/v1/admin/users/invite', headers=admin, json=body)
    assert invitation.status_code == 201
    token = parse_qs(urlparse(invitation.json()['invitation_url']).query)['invite'][0]
    assert api.post('/api/v1/auth/invitations/accept', json={'token': token, 'password': PASSWORD}).status_code == 422
    response = api.post('/api/v1/auth/invitations/accept', json={'token': token, 'password': PASSWORD, 'phone': PHONE})
    assert response.status_code == 200
    auth = {'Authorization': 'Bearer ' + response.json()['access_token']}
    assert api.get('/api/v1/profile', headers=auth).json()['phone'] == PHONE
    assert api.patch('/api/v1/admin/users/newtech@example.invalid', headers=admin, json={'patient_ids': ['SYN-A']}).status_code == 422
    assert api.patch('/api/v1/admin/users/newtech@example.invalid', headers=login(api, 'doctor'), json={'is_active': False}).status_code == 403
    assert api.patch('/api/v1/admin/users/newtech@example.invalid', headers=admin, json={'is_active': False}).status_code == 200
    assert db.users.count_documents({'username': 'newtech@example.invalid'}) == 1
    assert db.patients.count_documents({}) == 3
    assert api.get('/api/v1/profile', headers=auth).status_code == 401
    assert api.post('/api/v1/auth/login', json={'username': 'newtech@example.invalid', 'password': PASSWORD}).status_code == 401
    assert api.patch('/api/v1/admin/users/newtech@example.invalid', headers=admin, json={'is_active': True}).status_code == 200
    assert api.get('/api/v1/profile', headers=auth).status_code == 401


def test_registration_existing_link_requires_admin_and_preserves_password(accounts):
    api, db = accounts
    before = db.users.find_one({'role': 'caregiver'})['password_hash']
    payload = {'full_name': 'New Synthetic Patient', 'email': 'newpatient@example.invalid', 'password': PASSWORD,
        'phone': PHONE, 'linked_contacts': [{'role': 'caregiver', 'full_name': 'Synthetic Caregiver', 'email': 'caregiver@example.invalid', 'phone': PHONE}]}
    response = api.post('/api/v1/auth/register', json=payload)
    assert response.status_code == 201
    pid = response.json()['patient_id']
    assert pid not in db.users.find_one({'role': 'caregiver'})['patient_ids']
    assert api.post('/api/v1/auth/register', json=payload).status_code == 409
    assert api.post('/api/v1/auth/register', json={**payload, 'email': 'bad-email'}).status_code == 422
    for role in ['admin', 'technician']:
        assert api.post('/api/v1/auth/register', json={**payload, 'role': role}).status_code == 422
    contact = db.patient_contacts.find_one({'patient_id': pid})
    endpoint = '/api/v1/admin/patient-contacts/' + contact['contact_id'] + '/assign'
    assert api.post(endpoint, headers=login(api, 'caregiver')).status_code == 403
    assert api.post(endpoint, headers=login(api, 'admin')).status_code == 200
    user = db.users.find_one({'role': 'caregiver'})
    assert user['password_hash'] == before and user['patient_ids'].count(pid) == 1
    assert api.post(endpoint, headers=login(api, 'admin')).status_code == 404
    assert api.get('/api/v1/profile', headers=login(api, 'newpatient')).json()['phone'] == PHONE


def test_unauthenticated_and_safe_encryption_failure(accounts, monkeypatch):
    api, db = accounts
    assert api.get('/api/v1/profile').status_code == 401
    assert api.get('/api/v1/profile/links').status_code == 401
    auth = login(api)
    monkeypatch.setattr(settings, 'emergency_contact_encryption_key', '')
    assert api.get('/api/v1/profile', headers=auth).json()['phone_state'] == 'unavailable'
    assert api.patch('/api/v1/profile', headers=auth, json=form()).status_code == 503
    assert db.users.find_one({'role': 'patient'})['full_name'] == 'Synthetic patient'


def test_optional_fields_preserved_and_legacy_technician_deactivated(accounts):
    api, db = accounts
    patient = login(api)
    db.users.update_one({'role': 'patient'}, {'$set': {'address': 'Retained address', 'date_of_birth': '1950-01-01'}})
    response = api.patch('/api/v1/profile', headers=patient, json={'full_name': 'New Name', 'phone': PHONE})
    assert response.status_code == 200
    assert response.json()['address'] == 'Retained address' and response.json()['date_of_birth'] == '1950-01-01'
    db.users.update_one({'role': 'technician'}, {'$set': {'patient_ids': ['SYN-A']}})
    response = api.patch('/api/v1/admin/users/technician@example.invalid', headers=login(api, 'admin'), json={'is_active': False})
    assert response.status_code == 200
    assert db.users.find_one({'role': 'technician'})['patient_ids'] == ['SYN-A']


def test_invitation_activation_and_invalid_association(accounts):
    api, db = accounts
    admin = login(api, 'admin')
    body = {'full_name': 'Synthetic Invite', 'email': 'invited@example.invalid', 'role': 'doctor', 'patient_ids': ['SYN-A', 'SYN-B']}
    invitation = api.post('/api/v1/admin/users/invite', headers=admin, json=body).json()
    token = parse_qs(urlparse(invitation['invitation_url']).query)['invite'][0]
    payload = {'token': token, 'password': PASSWORD, 'phone': PHONE}
    response = api.post('/api/v1/auth/invitations/accept', json=payload)
    assert response.status_code == 200
    assert db.users.find_one({'username': body['email']})['patient_ids'] == ['SYN-A', 'SYN-B']
    assert api.post('/api/v1/auth/invitations/accept', json=payload).status_code == 400
    assert api.post('/api/v1/admin/users/invite', headers=admin, json={**body, 'patient_ids': ['MISSING'], 'email': 'other@example.invalid'}).status_code == 422
    db.patient_contacts.insert_one({'contact_id': 'orphan', 'patient_id': 'MISSING', 'email': 'caregiver@example.invalid', 'role': 'caregiver', 'link_status': 'existing_account_requires_admin_assignment'})
    assert api.post('/api/v1/admin/patient-contacts/orphan/assign', headers=admin).status_code == 409
    invitation = account_invitations.create_invitation(email='orphan@example.invalid', full_name='Synthetic Orphan', role='doctor', patient_ids=['MISSING'], invited_by='admin@example.invalid')
    token = parse_qs(urlparse(invitation['invitation_url']).query)['invite'][0]
    assert api.post('/api/v1/auth/invitations/accept', json={**payload, 'token': token}).status_code == 409
    assert db.users.count_documents({'username': 'orphan@example.invalid'}) == 0
