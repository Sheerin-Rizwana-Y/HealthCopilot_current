"""Doctor-controlled diagnoses and notes; atomic, bounded, append-only histories."""
import hashlib
import json
from datetime import datetime, timezone
from bson import BSON, ObjectId
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from .database import db
from .dependencies import get_current_user, require_permission, require_patient_access
from .serialization import serialize_document
from .diagnosis_schemas import (SelfReport, DiagnosisCreate, Review, StatusChange,
    Clarification, NoteCreate, NoteAmend, Verification, ClinicalStatus)

router = APIRouter(prefix='/api/v1/patients/{patient_id}', tags=['Diagnosis review'])
MAX_BYTES = 15 * 1024 * 1024  # Reject before MongoDB's 16 MiB limit; never truncate.
KEY = Header(min_length=8, max_length=128, pattern=r'^[A-Za-z0-9_-]+$')


def utcnow():
    now = datetime.now(timezone.utc)
    return now.replace(microsecond=(now.microsecond // 1000) * 1000)


def scope(patient, user, permission='medical.read'):
    require_permission(user, permission)
    require_patient_access(patient, user)


def public(row):
    return serialize_document({k: v for k, v in row.items() if k not in {'_id', 'history'}})


def command(user, key, payload, action):
    token = hashlib.sha256(json.dumps([user['username'], key]).encode()).hexdigest()
    digest = hashlib.sha256(json.dumps({'action': action, 'body': payload.model_dump(mode='json')}, sort_keys=True).encode()).hexdigest()
    return token, digest


def get(collection, patient, identity):
    row = collection.find_one({'patient_id': patient, '_id': identity})
    if row is None: raise HTTPException(404, 'Clinical record not found')
    return row


def replay(row, token, digest):
    for event in row['history']:
        if event['command_key'] == token:
            if event['fingerprint'] != digest:
                raise HTTPException(409, 'Idempotency key already used for a different request')
            return public(row)
    return None


def references(patient, refs):
    """Validate ownership and pin mutable references to an existing version."""
    targets = {'symptom_episode': ('symptom_episodes', 'episode_id'),
        'measurement': ('periodic_measurements', 'measurement_id'),
        'report': ('reports', 'report_id'), 'legacy_history': ('history', '_id'),
        'monitoring_configuration': ('monitoring_configurations', 'configuration_id'),
        'condition': ('medical_conditions', 'condition_id')}
    result = []
    for ref in refs:
        name, field = targets[ref.kind]
        identity = ref.record_id
        if field == '_id':
            if not ObjectId.is_valid(identity): raise HTTPException(422, 'Invalid reference identifier')
            identity = ObjectId(identity)
        row = db[name].find_one({'patient_id': patient, field: identity})
        if row is None: raise HTTPException(422, 'Reference is unavailable for this patient')
        item = ref.model_dump()
        if ref.kind in {'symptom_episode', 'monitoring_configuration', 'condition'}:
            version = ref.version if ref.version is not None else row['version']
            events = row.get('observations', []) if ref.kind == 'symptom_episode' else row.get('history', [])
            if version != row['version'] and not any(e['version'] == version for e in events):
                raise HTTPException(422, 'Referenced version is unavailable')
            item['version'] = version
        elif ref.version is not None:
            raise HTTPException(422, 'This reference does not support versions')
        result.append(item)
    return result


def entry(row, user, token, digest, action, reason, refs):
    return {'version': row['version'], 'action': action, 'reason': reason,
        'actor': user['username'], 'actor_role': user['role'], 'recorded_at': row['updated_at'],
        'references': refs, 'snapshot': public(row), 'command_key': token, 'fingerprint': digest}


def budget(row):
    if len(BSON.encode(row)) > MAX_BYTES:
        raise HTTPException(409, 'Clinical record storage limit reached; history retained; contact support')


def insert(collection, patient, payload, key, user, action, fields, reason='', refs=()):
    token, digest = command(user, key, payload, action)
    identity = hashlib.sha256(json.dumps([patient, action, token]).encode()).hexdigest()
    old = collection.find_one({'_id': identity, 'patient_id': patient})
    if old is not None: return replay(old, token, digest)
    validated = references(patient, refs)
    fields = {**fields, 'references': validated}
    now = utcnow()
    id_field = 'note_id' if action == 'clinical_note' else 'condition_id'
    row = {'_id': identity, id_field: identity, 'patient_id': patient, **fields,
        'reported_by': user['username'], 'reporter_role': user['role'],
        'created_at': now, 'updated_at': now, 'updated_by': user['username'], 'version': 1}
    row['history'] = [entry(row, user, token, digest, action, reason, validated)]
    budget(row)
    try: collection.insert_one(row)
    except DuplicateKeyError:
        return replay(get(collection, patient, identity), token, digest)
    return public(row)


def update(collection, row, payload, key, user, action, fields, reason='', refs=()):
    token, digest = command(user, key, payload, action)
    old = replay(row, token, digest)
    if old is not None: return old
    if payload.expected_version != row['version']:
        raise HTTPException(409, 'Record changed; refresh before updating')
    validated = references(row['patient_id'], refs)
    fields = {**fields, 'references': validated, 'version': row['version'] + 1, 'updated_at': utcnow(), 'updated_by': user['username']}
    candidate = {**row, **fields}
    event = entry(candidate, user, token, digest, action, reason, validated)
    candidate['history'] = [*row['history'], event]
    budget(candidate)
    changed = collection.find_one_and_update({'_id': row['_id'], 'patient_id': row['patient_id'], 'version': payload.expected_version},
        {'$set': fields, '$push': {'history': event}}, return_document=ReturnDocument.AFTER)
    if changed is None:
        old = replay(get(collection, row['patient_id'], row['_id']), token, digest)
        if old is not None: return old
        raise HTTPException(409, 'Record changed; refresh before updating')
    return public(changed)


def precheck(row, payload, key, user, action):
    token, digest = command(user, key, payload, action)
    old = replay(row, token, digest)
    if old is not None: return old
    if payload.expected_version != row['version']:
        raise HTTPException(409, 'Record changed; refresh before updating')
    return None


@router.post('/medical-conditions', status_code=201)
def submit_medical_condition(patient_id: str, payload: SelfReport, idempotency_key: str = KEY, user=Depends(get_current_user)):
    scope(patient_id, user, 'conditions.report')
    fields = payload.model_dump(mode='json')
    fields.update(source='patient_self_report', verification_status='pending_review', clinical_status='unknown',
        original_report=payload.model_dump(mode='json'), last_review=None)
    return insert(db.medical_conditions, patient_id, payload, idempotency_key, user, 'self_report', fields)


@router.post('/diagnoses', status_code=201)
def create_diagnosis(patient_id: str, payload: DiagnosisCreate, idempotency_key: str = KEY, user=Depends(get_current_user)):
    scope(patient_id, user, 'diagnoses.write')
    fields = payload.model_dump(mode='json', exclude={'reason', 'references'})
    fields.update(source='doctor_diagnosis', verification_status='confirmed', original_report=None,
        last_review={'doctor': user['username'], 'action': 'doctor_diagnosis', 'reason': payload.reason,
            'recorded_at': utcnow(), 'version': 1})
    return insert(db.medical_conditions, patient_id, payload, idempotency_key, user, 'doctor_diagnosis', fields, payload.reason, payload.references)


@router.get('/medical-conditions')
def list_medical_conditions(patient_id: str, verification_status: Verification | None = None,
    clinical_status: ClinicalStatus | None = None, offset: int = Query(0, ge=0, le=100000),
    limit: int = Query(50, ge=1, le=200), user=Depends(get_current_user)):
    scope(patient_id, user)
    query = {'patient_id': patient_id}
    if verification_status is not None: query['verification_status'] = verification_status
    if clinical_status is not None: query['clinical_status'] = clinical_status
    return [public(row) for row in db.medical_conditions.find(query, {'history': 0}).sort('condition_id', 1).skip(offset).limit(limit)]


@router.get('/medical-conditions/{condition_id}')
def read_medical_condition(patient_id: str, condition_id: str, user=Depends(get_current_user)):
    scope(patient_id, user)
    return public(get(db.medical_conditions, patient_id, condition_id))


def history(row, offset, limit):
    return serialize_document([{k: v for k, v in e.items() if k not in {'command_key', 'fingerprint'}}
        for e in row['history'][offset:offset + limit]])


@router.get('/medical-conditions/{condition_id}/history')
def medical_condition_history(patient_id: str, condition_id: str, offset: int = Query(0, ge=0, le=100000),
    limit: int = Query(50, ge=1, le=200), user=Depends(get_current_user)):
    scope(patient_id, user)
    return history(get(db.medical_conditions, patient_id, condition_id), offset, limit)


@router.post('/medical-conditions/{condition_id}/review')
def review_medical_condition(patient_id: str, condition_id: str, payload: Review, idempotency_key: str = KEY, user=Depends(get_current_user)):
    scope(patient_id, user, 'diagnoses.write')
    row = get(db.medical_conditions, patient_id, condition_id)
    old = precheck(row, payload, idempotency_key, user, payload.action)
    if old is not None: return old
    allowed = {'confirm': {'pending_review', 'needs_clarification'},
        'reject': {'pending_review', 'needs_clarification', 'confirmed'},
        'correct': {'pending_review', 'needs_clarification', 'confirmed', 'rejected'},
        'request_clarification': {'pending_review', 'rejected'}}
    if row['verification_status'] not in allowed[payload.action]:
        raise HTTPException(409, 'Invalid verification transition')
    if payload.action == 'request_clarification' and row['source'] != 'patient_self_report':
        raise HTTPException(409, 'Clarification requires a patient self-report')
    status = {'confirm': 'confirmed', 'correct': 'confirmed', 'reject': 'rejected', 'request_clarification': 'needs_clarification'}[payload.action]
    fields = {'verification_status': status, 'last_review': {'doctor': user['username'], 'action': payload.action,
        'reason': payload.reason, 'recorded_at': utcnow(), 'version': row['version'] + 1}}
    if payload.correction:
        corrected = payload.correction.model_dump(mode='json')
        if all(row[k] == v for k, v in corrected.items()): raise HTTPException(422, 'Correction must change condition information')
        fields.update(corrected)
        fields['clinical_status'] = 'unknown'  # A corrected diagnosis needs an explicit status decision.
    if status != 'confirmed': fields['clinical_status'] = 'unknown'
    return update(db.medical_conditions, row, payload, idempotency_key, user, payload.action, fields, payload.reason, payload.references)


@router.post('/medical-conditions/{condition_id}/clinical-status')
def change_condition_status(patient_id: str, condition_id: str, payload: StatusChange, idempotency_key: str = KEY, user=Depends(get_current_user)):
    scope(patient_id, user, 'diagnoses.write')
    row = get(db.medical_conditions, patient_id, condition_id)
    old = precheck(row, payload, idempotency_key, user, 'clinical_status')
    if old is not None: return old
    if row['verification_status'] != 'confirmed': raise HTTPException(409, 'Clinical status requires a confirmed condition')
    if row['clinical_status'] == payload.clinical_status: raise HTTPException(422, 'Clinical status is unchanged')
    return update(db.medical_conditions, row, payload, idempotency_key, user, 'clinical_status',
        {'clinical_status': payload.clinical_status}, payload.reason)


@router.post('/medical-conditions/{condition_id}/clarifications')
def respond_condition_clarification(patient_id: str, condition_id: str, payload: Clarification, idempotency_key: str = KEY, user=Depends(get_current_user)):
    scope(patient_id, user, 'conditions.report')
    row = get(db.medical_conditions, patient_id, condition_id)
    old = precheck(row, payload, idempotency_key, user, 'clarification_response')
    if old is not None: return old
    if row['source'] != 'patient_self_report' or row['verification_status'] != 'needs_clarification':
        raise HTTPException(409, 'No clarification requested')
    return update(db.medical_conditions, row, payload, idempotency_key, user, 'clarification_response',
        {'verification_status': 'pending_review'}, payload.response)


def note_query(patient, user):
    query = {'patient_id': patient}
    options = [{'visibility': 'care_team'}]
    if user['role'] in {'doctor', 'patient'}: options.append({'visibility': 'patient'})
    if user['role'] == 'doctor': options.append({'reported_by': user['username']})
    query['$or'] = options
    return query


def get_note(patient, note_id, user):
    query = note_query(patient, user)
    query['_id'] = note_id
    row = db.clinical_notes.find_one(query)
    if row is None: raise HTTPException(404, 'Clinical note not found')
    return row


@router.post('/clinical-notes', status_code=201)
def create_clinical_note(patient_id: str, payload: NoteCreate, idempotency_key: str = KEY, user=Depends(get_current_user)):
    scope(patient_id, user, 'diagnoses.write')
    fields = payload.model_dump(mode='json', exclude={'references'})
    fields['source'] = 'doctor_clinical_note'
    return insert(db.clinical_notes, patient_id, payload, idempotency_key, user, 'clinical_note', fields, refs=payload.references)


@router.get('/clinical-notes')
def list_clinical_notes(patient_id: str, offset: int = Query(0, ge=0, le=100000), limit: int = Query(50, ge=1, le=200), user=Depends(get_current_user)):
    scope(patient_id, user)
    return [public(r) for r in db.clinical_notes.find(note_query(patient_id, user), {'history': 0}).sort('note_id', 1).skip(offset).limit(limit)]


@router.get('/clinical-notes/{note_id}')
def read_clinical_note(patient_id: str, note_id: str, user=Depends(get_current_user)):
    scope(patient_id, user)
    return public(get_note(patient_id, note_id, user))


@router.get('/clinical-notes/{note_id}/history')
def clinical_note_history(patient_id: str, note_id: str, offset: int = Query(0, ge=0, le=100000), limit: int = Query(50, ge=1, le=200), user=Depends(get_current_user)):
    scope(patient_id, user)
    return history(get_note(patient_id, note_id, user), offset, limit)


@router.post('/clinical-notes/{note_id}/amendments')
def amend_clinical_note(patient_id: str, note_id: str, payload: NoteAmend, idempotency_key: str = KEY, user=Depends(get_current_user)):
    scope(patient_id, user, 'diagnoses.write')
    row = get_note(patient_id, note_id, user)
    if row['reported_by'] != user['username']: raise HTTPException(403, 'Only the note author can amend it')
    old = precheck(row, payload, idempotency_key, user, 'note_amendment')
    if old is not None: return old
    # Immutable visibility prevents sharing historical private text through amendments.
    if payload.visibility != row['visibility']: raise HTTPException(422, 'Visibility is immutable; create a separately authored shared note')
    fields = payload.model_dump(mode='json', exclude={'expected_version', 'reason', 'references'})
    return update(db.clinical_notes, row, payload, idempotency_key, user, 'note_amendment', fields, payload.reason, payload.references)
