"""Real MongoDB integration with generated PDFs only; never uses the configured app DB."""
import io
import os
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient
from filelock import FileLock
from pymongo import MongoClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import main, dependencies, report_worker
from app.config import settings
from app.migrate_reports import migrate
from app.services import reports, rag_service


def pdf_bytes(text="SYNTHETIC MEDICAL REPORT - TEST ONLY\nPatient: Demo Patient\nFictional test observation"):
    with pymupdf.open() as doc:
        page = doc.new_page()
        if text:
            page.insert_text((40, 40), text)
        return doc.tobytes()


@pytest.fixture
def system(tmp_path, monkeypatch):
    uri = os.getenv("LIFORA_TEST_MONGO_URI")
    if not uri:
        pytest.skip("Set LIFORA_TEST_MONGO_URI to an isolated synthetic MongoDB instance")
    # Explicit opt-in to a separate database; no database name from .env is used.
    client = MongoClient(uri, serverSelectionTimeoutMS=2000, tz_aware=True)
    client.admin.command("ping")
    name = "lifora_pr02_test_" + uuid.uuid4().hex
    database = client[name]
    migrate(database.reports, apply=True)
    for patient in ["demo_patient", "synthetic_other"]:
        database.patients.insert_one({"patient_id": patient, "synthetic": True, "owner_username": "synthetic@example.invalid"})
    monkeypatch.setattr(main, "db", database)
    monkeypatch.setattr(dependencies, "db", database)
    monkeypatch.setattr(settings, "upload_dir", tmp_path / "uploads")
    monkeypatch.setattr(settings, "allow_real_report_uploads", False)
    monkeypatch.setattr(settings, "max_upload_mb", 1)
    user = {"username": "synthetic@example.invalid", "full_name": "Synthetic Tester", "role": "caregiver", "patient_ids": ["demo_patient"]}
    main.app.dependency_overrides[dependencies.get_current_user] = lambda: user
    api = TestClient(main.app)  # No lifespan: no app initialization, seed or notification jobs.
    try:
        yield api, database, user
    finally:
        api.close()
        main.app.dependency_overrides.clear()
        # Only the randomly named synthetic DB created above.
        client.drop_database(name)
        client.close()


def upload(api, content=None, filename="sample.pdf", patient="demo_patient", category="laboratory"):
    return api.post(f"/api/v1/patients/{patient}/reports", files={"file": (filename, content or pdf_bytes(), "application/pdf")}, data={"category": category})


def test_upload_durable_duplicate_and_available_before_index(system, monkeypatch):
    api, db, _ = system
    monkeypatch.setattr(rag_service, "index_report", lambda *a, **k: pytest.fail("Upload must not index"))
    content = pdf_bytes()
    response = upload(api, content)
    assert response.status_code == 201
    record = response.json()["report"]
    assert record["index_status"] == "queued" and record["category"] == "laboratory"
    assert record["uploader_name"] == "Synthetic Tester"
    assert not {"local_path", "uploader_id", "sha256"} & record.keys()
    stored = db.reports.find_one({"report_id": record["report_id"]})
    path = reports.report_path(stored)
    assert path.read_bytes() == content and (path.parent / "extracted.json").is_file()
    assert upload(api, content).json()["report"]["report_id"] == record["report_id"]
    assert db.reports.count_documents({}) == 1
    base = f'/api/v1/patients/demo_patient/reports/{record["report_id"]}'
    for suffix, disposition in [("view", "inline"), ("download", "attachment")]:
        response = api.get(f"{base}/{suffix}")
        assert response.status_code == 200 and response.content == content
        assert response.headers["content-disposition"].startswith(disposition)
        assert "no-store" in response.headers["cache-control"]


@pytest.mark.parametrize("role", ["patient", "family_member", "caregiver", "doctor", "admin", "technician"])
def test_role_matrix_and_cross_patient(system, role):
    api, db, user = system
    record = upload(api).json()["report"]
    user["role"] = role
    base = f'/api/v1/patients/demo_patient/reports/{record["report_id"]}'
    expected = 403 if role in {"technician", "admin"} else 200
    for suffix in ["", "/view", "/download"]:
        assert api.get(base + suffix).status_code == expected
    assert api.get('/api/v1/patients/demo_patient/reports').status_code == expected
    assert api.post(base + '/retry').status_code == expected
    assert upload(api).status_code == (403 if role in {"technician", "admin"} else 201)
    user["patient_ids"] = []
    for suffix in ["", "/view", "/download"]:
        assert api.get(base + suffix).status_code == 403
    assert api.post(base + '/retry').status_code == 403
    assert upload(api).status_code == 403
    assert api.get(f'/api/v1/patients/synthetic_other/reports/{record["report_id"]}/download').status_code in {403, 404}


def test_unauthenticated_denied(system):
    api, _, _ = system
    main.app.dependency_overrides.clear()
    assert api.get('/api/v1/patients/demo_patient/reports').status_code == 401
    assert upload(api).status_code == 401


@pytest.mark.parametrize("data,filename,category,status", [
    (b"not a PDF", "report.pdf", "general", 415),
    (b"%PDF-broken", "report.pdf", "general", 422),
    (b"%PDF-" + b"x" * 1048576, "report.pdf", "general", 413),
    (None, "report.exe", "general", 415),
    (None, "report.pdf", "bad-category", 422),
], ids=["signature", "malformed", "oversized", "extension", "category"])
def test_invalid_uploads(system, data, filename, category, status):
    api, db, _ = system
    assert upload(api, data, filename, category=category).status_code == status
    assert db.reports.count_documents({}) == 0


def test_scanned_encrypted_and_nonsynthetic_denied(system):
    api, db, _ = system
    assert upload(api, pdf_bytes("")).status_code == 422
    with pymupdf.open(stream=pdf_bytes(), filetype="pdf") as doc:
        encrypted = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="test-owner", user_pw="test-user")
    assert upload(api, encrypted).status_code == 422
    assert upload(api, pdf_bytes("Fictional but missing required synthetic marker")).status_code == 403
    assert db.reports.count_documents({}) == 0


def test_concurrent_duplicates_and_patient_scoping(system, monkeypatch):
    api, db, user = system
    content = pdf_bytes()
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: upload(api, content), range(6)))
    assert all(r.status_code == 201 for r in results), [(r.status_code, r.json()) for r in results if r.status_code != 201]
    assert len({r.json()["report"]["report_id"] for r in results}) == 1
    assert db.reports.count_documents({}) == 1
    assert len(list(settings.upload_dir.glob('*/*/*.pdf'))) == 1
    monkeypatch.setattr(settings, "allow_real_report_uploads", True)
    user["patient_ids"].append("synthetic_other")
    assert upload(api, content, patient="synthetic_other").status_code == 201
    assert db.reports.count_documents({}) == 2


def test_failure_retry_restart_and_safe_errors(system, caplog):
    api, db, _ = system
    record = upload(api).json()["report"]
    base = f'/api/v1/patients/demo_patient/reports/{record["report_id"]}'
    def fail(*a, **k):
        raise RuntimeError("SECRET_REPORT_TEXT patient_identifier credential")
    assert report_worker.process_one(db.reports, fail)
    response = api.get(base)
    assert response.json()["index_status"] == "failed"
    assert "SECRET_REPORT_TEXT" not in response.text + caplog.text
    assert "SECRET_REPORT_TEXT" not in str(db.reports.find_one({}))
    assert api.get(base + '/download').status_code == 200
    assert api.post(base + '/retry').json()["report"]["index_status"] == "queued"
    # Simulate process interruption after a durable claim; restart requeues under worker lock.
    db.reports.update_one({}, {"$set": {"index_status": "processing"}})
    with FileLock(str(settings.upload_dir / '.report-worker.lock')):
        report_worker.recover_interrupted(db.reports)
        called = []
        assert report_worker.process_one(db.reports, lambda *a, **k: called.append((a, k)))
    assert called[0][1]["cached_extraction"] is True
    assert api.get(base).json()["index_status"] == "indexed"
    assert not report_worker.process_one(db.reports, fail)
    assert api.post(base + '/retry').json()["report"]["index_status"] == "indexed"


def test_missing_and_cross_patient_storage_denied(system, tmp_path):
    api, db, _ = system
    record = upload(api).json()["report"]
    base = f'/api/v1/patients/demo_patient/reports/{record["report_id"]}'
    foreign = settings.upload_dir / "synthetic_other" / "report.pdf"
    foreign.parent.mkdir(parents=True)
    foreign.write_bytes(pdf_bytes())
    for path in [foreign, tmp_path / 'missing.pdf']:
        db.reports.update_one({}, {"$set": {"local_path": str(path)}})
        assert api.get(base + '/view').status_code == 404
        assert api.post(base + '/retry').status_code == 404
    report_worker.process_one(db.reports, lambda *a, **k: pytest.fail("must not index"))
    assert db.reports.find_one({})["error_code"] == "file_unavailable"


def test_migration_idempotent_preserves_legacy_and_rejects_duplicates(system):
    _, db, _ = system
    legacy = {"report_id": "legacy", "index_status": "failed", "index_error": "sensitive legacy error"}
    db.reports.insert_one(legacy.copy())
    migrate(db.reports, apply=True)
    assert db.reports.find_one({"report_id": "legacy"})["index_error"] == legacy["index_error"]
    assert "sensitive" not in str(reports.public_report(legacy))
    db.reports.drop_index(reports.INDEX_NAME)
    db.reports.insert_many([{"patient_id": "synthetic", "sha256": "same"} for _ in range(2)])
    with pytest.raises(ValueError):
        migrate(db.reports, apply=True)
    assert db.reports.count_documents({}) == 3


def test_setup_required(system):
    api, db, _ = system
    db.reports.drop_index(reports.INDEX_NAME)
    assert upload(api).status_code == 503


def test_pipeline_lock_excludes_second_process(tmp_path):
    source = Path(__file__).resolve().parents[2] / 'rag-llm' / 'src'
    env = {**os.environ, "PYTHONPATH": str(source), "LIFORA_RAG_ROOT": str(tmp_path)}
    code = 'from pipeline_lock import patient_lock; from filelock import Timeout\ntry:\n with patient_lock("synthetic").acquire(timeout=0): print("acquired")\nexcept Timeout: print("blocked")'
    path = tmp_path / 'embeddings' / 'patients' / 'synthetic'
    path.mkdir(parents=True)
    with FileLock(str(path / '.pipeline.lock')):
        result = subprocess.run([sys.executable, '-B', '-c', code], env=env, capture_output=True, text=True, check=True)
        assert result.stdout.strip() == 'blocked'
    result = subprocess.run([sys.executable, '-B', '-c', code], env=env, capture_output=True, text=True, check=True)
    assert result.stdout.strip() == 'acquired'


@pytest.mark.skipif(os.getenv("LIFORA_TEST_MODEL") != "1", reason="Opt in to cached, offline embedding inference")
def test_real_indexing_persistence_and_incomplete_publication(system, tmp_path, monkeypatch):
    api, db, _ = system
    root = tmp_path / 'rag'
    monkeypatch.setenv('LIFORA_RAG_ROOT', str(root))
    monkeypatch.setattr(settings,'rag_root',root)
    monkeypatch.setenv('HF_HUB_OFFLINE', '1')
    monkeypatch.setenv('TRANSFORMERS_OFFLINE', '1')
    record = upload(api).json()['report']
    # Crash a real worker after its Mongo claim while the patient pipeline lock is held.
    # A second worker must refuse ownership; a fresh process must recover and index.
    backend = Path(__file__).resolve().parents[1]
    env_worker = {**os.environ, 'PYTHONPATH': str(backend), 'MONGO_URI': os.environ['LIFORA_TEST_MONGO_URI'],
                  'MONGO_DB': db.name, 'REPORT_UPLOAD_DIR': str(settings.upload_dir)}
    lock_path = root / 'embeddings' / 'patients' / 'demo_patient' / '.pipeline.lock'
    lock_path.parent.mkdir(parents=True)
    def start_worker():
        return subprocess.Popen([sys.executable, '-B', '-m', 'app.report_worker'], env=env_worker,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    def await_status(status, process, timeout=90):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            assert process.poll() is None, 'Worker exited unexpectedly'
            if db.reports.find_one({})['index_status'] == status:
                return
            time.sleep(0.2)
        pytest.fail('Worker did not reach expected status')
    with FileLock(str(lock_path)):
        first = start_worker()
        try:
            await_status('processing', first, 15)
            second = subprocess.run([sys.executable, '-B', '-m', 'app.report_worker'], env=env_worker,
                capture_output=True, text=True, timeout=15)
            assert second.returncode == 1
            assert 'Another report worker' in second.stderr
        finally:
            first.terminate()
            first.wait(timeout=15)
    restarted = start_worker()
    try:
        await_status('indexed', restarted)
    finally:
        restarted.terminate()
        restarted.wait(timeout=15)
    stored = db.reports.find_one({})
    assert stored['index_status'] == 'indexed', stored.get('error_code')
    assert stored['attempts'] == 2
    # New uploads reuse cached extraction and do not create a second PDF in the RAG tree.
    assert not list(root.rglob('*.pdf'))
    source = Path(__file__).resolve().parents[2] / 'rag-llm' / 'src'
    env = {**os.environ, 'PYTHONPATH': str(source)}
    import json
    core=rag_service._load_rag_module("patient_index")
    refs={stored['report_id']:core.report_ref(stored)}
    code = 'from retrieve import retrieve; import json,sys; rows=retrieve("demo_patient","fictional observation",authorized_reports=json.loads(sys.argv[1])); assert rows and rows[0]["source_file"]=="sample.pdf"; print("restart retrieval passed")'
    result = subprocess.run([sys.executable, '-B', '-c', code,json.dumps(refs)], env=env, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, 'Offline retrieval subprocess failed'
    assert 'restart retrieval passed' in result.stdout
    original_write=core.faiss.write_index
    original_pointer=core.pointer(root,'demo_patient')
    second=upload(api,pdf_bytes("SYNTHETIC MEDICAL REPORT - TEST ONLY\nPatient: Demo Patient\nFictional second report")).json()['report']
    def interrupted(*a, **k):raise OSError('synthetic interrupted publication')
    monkeypatch.setattr(core.faiss,'write_index',interrupted)
    report_worker.process_one(db.reports)
    assert db.reports.find_one({'report_id':second['report_id']})['index_status']=='failed'
    assert core.pointer(root,'demo_patient')==original_pointer
    assert core.search(root,'demo_patient','fictional observation',3,refs)['items']
    monkeypatch.setattr(core.faiss,'write_index',original_write)
    base=f'/api/v1/patients/demo_patient/reports/{second["report_id"]}'
    assert api.post(base+'/retry').status_code==200
    report_worker.process_one(db.reports)
    assert db.reports.find_one({'report_id':second['report_id']})['index_status']=='indexed'
    refs.update({r['report_id']:core.report_ref(r) for r in db.reports.find({})})
    assert len(core.load(root,'demo_patient',refs)['metadata']['reports'])==2
