# PR02 — Secure report access and durable background indexing

Branch: `fix/report-upload`. Implementation is under local review; no commit, push, PR or merge has been performed.

## Behavior and API

Uploads validate and extract a text PDF once, fsync the original and a private extraction sidecar, then insert a durable queued MongoDB report. Indexing runs in a separate process. The API never waits for embeddings. The worker reuses extraction and does not copy new PDFs into the RAG report directory. Existing files, document identifiers and citations remain supported.

All routes require authentication, an allowed role (patient, family_member, caregiver, doctor or admin), and the existing patient association check. Admin retains existing administrative access. Technicians are denied even if incorrectly assigned a patient. Files must resolve inside the specified patient's upload directory; redirects through patient-directory symlinks are rejected. No token is placed in a URL. PDF responses use private/no-store caching, nosniff and a sandbox CSP.

| Method | Path below `/api/v1/patients/{patient_id}` | Behavior |
|---|---|---|
| POST | `/reports` | Multipart `file`, optional `category`; 201 with `{report, message}` after storage; indexing is queued |
| GET | `/reports` | Authorized report metadata, including safe processing status |
| GET | `/reports/{report_id}` | Single report status |
| GET | `/reports/{report_id}/view` | Authenticated inline PDF |
| GET | `/reports/{report_id}/download` | Authenticated attachment |
| POST | `/reports/{report_id}/retry` | Failed → queued; queued/processing/indexed are unchanged; checks stored file availability |

Categories: general, laboratory, discharge, prescription, imaging, other. Legacy missing categories/uploader fields display as not recorded. Validation rejects unsupported extension/MIME/signature (415), oversized uploads (413), malformed/encrypted/scanned/empty PDFs or invalid categories (422). Unauthenticated requests return 401; denied role/association 403; unavailable documents 404. Missing migration returns 503 for upload/retry. Duplicate uploads retain the original response contract (201) and return the existing patient-scoped record without starting another job. A failed duplicate must use explicit retry.

Persisted lifecycle: queued → processing → indexed/failed. Attempts and timestamps are retained. Uploading is a browser state; uploaded is acknowledged by the storage response. No in-memory queue is used. Failure codes/messages are fixed and safe; raw legacy errors, paths, hashes and subprocess output are excluded from responses. Report contents and patient identifiers are not emitted by the indexing worker/stages. Run Uvicorn with `--no-access-log` to avoid identifiers in URL access logs.

## Worker and concurrency

From `backend`, using the project-root environment:

```powershell
& ..\.venv\Scripts\python.exe -m app.report_worker
& ..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Run the worker in a separate terminal or supervised service. API and worker must share MongoDB, `REPORT_UPLOAD_DIR` (default project `data/uploads`) and `LIFORA_RAG_ROOT` (default project `rag-llm`). `REPORT_WORKER_POLL_SECONDS` defaults to 2. This is a single-host/shared-local-storage design, not a distributed queue. Stop all old backend/CLI writers before rollout; do not run old and new versions against the same indexes.

An OS-backed worker lock prevents a second worker using the same upload directory. After acquiring that lock on startup, the worker requeues interrupted processing and legacy indexing records. Exceptions become failed records for explicit retry. Database failures stop the worker safely; a supervisor/operator must restart it. A process termination releases filesystem locks; the next worker recovers the durable claim. A hung model requires an operator to stop/restart the worker. No detached subprocess can continue indexing after worker termination.

Per-patient filesystem locks serialize ingestion, chunking, building and retrieval, including CLI stages. A publication marker blocks retrieval if index/metadata writing is interrupted. PR03 remains responsible for complete atomic generation publication, last-good-index availability and broader persistence diagnostics. This marker is fail-closed, not a claim of atomic publication or power-loss durability. Local files and MongoDB are not one transaction: a crash/ambiguous DB acknowledgement can leave an unreferenced upload directory. Preserve it for approved reconciliation; no automatic deletion of historical/orphan data is introduced.

The existing MiniLM model must be cached before use. Index building and patient retrieval use local-only loading; missing/incompatible cache yields failed processing without downloading a model or contacting Groq. No new ML classifier integration or clinical threshold change is included. `filelock>=3.18,<5.0` is now explicit in backend requirements; version 4.2.0 was already installed and used for verification. No packages were installed or upgraded.

## Migration, backup and rollback

No migration was executed against the application database. Test migrations use only disposable synthetic databases.

Before an approved deployment, stop writers and back up the selected MongoDB database and the complete upload/RAG directories to an access-controlled destination. Verify the backup restore on an isolated copy. Use MongoDB Database Tools with privately supplied environment variables, not credentials in command text:

```powershell
mongodump --uri "$env:MONGO_URI" --db "$env:MONGO_DB" --archive="$env:LIFORA_BACKUP_ARCHIVE" --gzip
# Restore only into a separate isolated server for verification:
mongorestore --uri "$env:LIFORA_RESTORE_TEST_URI" --archive="$env:LIFORA_BACKUP_ARCHIVE" --gzip
```

Do not run backup/restore/migration against live data without owner approval. Copy the approved upload/RAG directories using a filesystem backup tool that preserves permissions; never publish these backups. Tools must be available before execution; none were installed for PR02.

From `backend`:

```powershell
& ..\.venv\Scripts\python.exe -m app.migrate_reports          # read-only duplicate count
& ..\.venv\Scripts\python.exe -m app.migrate_reports --apply  # approval required
```

The additive, idempotent migration creates `report_patient_digest_unique` (patient_id + sha256, unique for string hashes), `report_queue_status`, and `report_lookup`. It reports only duplicate-group counts and refuses duplicates without deleting/merging data. It does not rewrite legacy records or require a new collection. Queue fields are added to newly uploaded or processed records. Apply with uploads paused. API upload/retry and worker startup verify the required unique index.

Rollback: stop the new worker and pause uploads; retain new report records, files, sidecars and additive indexes. Drain/resolve queued work using this worker before restoring the old application release: old code does not understand queued/processing jobs and synchronous retries can conflict with an active worker. Do not discard queued records. If an interrupted publication marker exists, complete a rebuild using this version before reverting reader code. Restore the matched DB/files backup only under an explicitly approved data-recovery plan; never overwrite newer patient records automatically. No automatic destructive down migration is supplied.

## Verification

Results and exact commands are recorded in PROJECT_PROGRESS.md after the final checks. Tests generate PDFs in pytest temporary storage and create randomly named `lifora_pr02_test_*` databases only on an explicitly supplied `LIFORA_TEST_MONGO_URI`. Each test removes only its own temporary database. Offline model tests require `LIFORA_TEST_MODEL=1`; absence is reported as a skip, never a pass. No actual patient records are opened.

Browser workflow: authorized user → Medical reports → select synthetic PDF/category → upload → queued status → view/download before indexing → worker processes → indexed status. For a failed job, the same document remains downloadable and Retry requeues it. Verify small-screen layout, patient change/logout cleanup, and authorization independently of UI hiding.

## Changed-file inventory

Backend/config: `.env.example`, `backend/requirements.txt`, `backend/app/config.py`, `backend/app/main.py`, `backend/app/services/reports.py` (new), `backend/app/services/rag_service.py`, `backend/app/report_worker.py` (new), `backend/app/migrate_reports.py` (new).

Frontend: `frontend/src/ReportsPanel.jsx` (new), `frontend/src/App.jsx`, `frontend/src/api.js`, `frontend/src/styles.css`.

RAG: `rag-llm/src/pipeline_lock.py` (new), `ingest_pdf.py`, `chunk_documents.py`, `build_index.py`, `retrieve.py`, `update_knowledge_base.py`. The legacy updater explicitly passes its staging root to subprocesses so the new root configuration cannot redirect staged writes to production.

Tests: `backend/tests/test_reports.py` (new), `backend/tests/test_reports_browser.py` (new), `rag-llm/src/test_phase3_security.py` (fixture compatibility and staging-isolation regression).

Documentation: this file (new), `docs/PROJECT_PROGRESS.md`, `docs/DEVELOPMENT_ROADMAP.md`, `docs/TESTING_GUIDELINES.md`, `docs/GITHUB_ACHIEVEMENTS.md`. The owner-supplied reference pack was already untracked; its progress/roadmap/testing/achievement files now include PR02 evidence. `docs/PR01_REGISTRATION.md` remains the owner's pre-existing modification and was not edited by this task. No patient artifacts, secrets, generated indexes or build outputs should be staged.

## Proposed pull request

Title: **Secure report access and add durable background indexing**

Medical report uploads previously waited for extraction and FAISS indexing, and users had no report-view/download controls. Uploads now acknowledge durable storage and persist queued work for a separate restartable worker. Authorized patient, family, caregiver, doctor and admin users can view/download stored PDFs and retry failed processing; backend role and patient checks enforce access.

Adds patient-scoped concurrent duplicate protection, reusable extraction, uploader/category metadata, safe error responses, shared index locks and incomplete-publication detection. Includes an additive migration, worker/backup/rollback instructions and a compatible staging-root update for the existing research CLI. Deterministic emergency rules and classifier/hardware integration are unchanged.

Validation: 59 backend/integration/browser tests; 17 RAG safety regressions; 5 frontend registration tests; Vite production build; scoped whitespace checks. Tests use only disposable MongoDB, generated PDFs and the cached offline embedding model. Real worker termination/restart, fresh-process retrieval, browser upload/view/download/retry/mobile/logout and denied cross-patient access were exercised. One installed Starlette/httpx deprecation warning remains.

Deployment requires an approved backup/migration and a supervised single-host worker. Full atomic index publication remains PR03; incomplete writes currently block retrieval until retry. OCR, distributed workers, automatic orphan cleanup and a guaranteed upload latency are not included. No application-database migration was run and no PR has been created yet.
