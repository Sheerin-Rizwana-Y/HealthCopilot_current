# Testing guidelines
Master requirements section 20 is authoritative. Use synthetic patients and isolated MongoDB, temp report storage and indexes. Never test against real records. Inspect requirements and package scripts first.

From root PowerShell: `& .\.venv\Scripts\python.exe -m pytest backend/tests -v` (if imports require backend cwd, use Push-Location backend then `& ..\.venv\Scripts\python.exe -m pytest tests -v`). Frontend: `cd frontend; node --test tests/registrationValidation.test.js; npm run build`. Run additional tests defined in package.json. Do not install or upgrade without approval. Record exact output, failures, skipped tests and environment.

Backend startup from backend: `& ..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`. Frontend from frontend: `npm run dev`. Verify configuration without printing secrets.

Acceptance coverage: registration and invitations; role matrix and cross-patient denial; secure upload/download, invalid/oversized PDFs, duplicates, failed indexing/retry/restart, empty index, Groq outage; Maya hypertension/diabetes/knee pain/cough; Leo hypertension only/cold; thyroid custom profile; event recurrence and no unchanged daily reporting; actual timestamp trends; overdue reminders not emergency; medication permissions and >3 confirmed consecutive missed days, unknown not missed; alert dedup and deterministic fallback; responsive dashboards. Verify model preprocessing, feature contract, inference and baseline comparison with reproducible evidence, no invented metrics. Hardware integration remains pending until tested.

For migrations: backup first, dry run on synthetic copy, additive/idempotent migration, verify indexes and rollback. Never execute live migration without approval. CI should use synthetic fixtures and no secrets; propose workflow when dependencies and test commands are validated.

## PR02 isolated verification

`backend/tests/test_reports.py` requires explicit `LIFORA_TEST_MONGO_URI` pointing to a disposable MongoDB instance. It never uses the application DB name and creates/drops only randomly named synthetic databases. Run from `backend` to avoid the existing registration test's root import-path problem. Do not run against a live server even with a test database name.

Set `LIFORA_TEST_MODEL=1`, `HF_HUB_OFFLINE=1`, and `TRANSFORMERS_OFFLINE=1` for real cached-model indexing, worker termination/restart and fresh-process retrieval. Without the opt-in, that test skips. `LIFORA_TEST_BROWSER=1` plus `LIFORA_TEST_CHROME` enables the installed headless Chrome/CDP workflow against a freshly built frontend. It needs the existing websocket-client package and free loopback ports 8000, 5173 and 9228; no browser/driver downloads. Browser tests use a synthetic authentication override; production authentication still has independent API tests. See PROJECT_PROGRESS.md for exact executed commands/results. Current full run: 59 passed, no skips; frontend registration tests: 5 passed; production build passed.

Start an approved disposable MongoDB 7 container using tmpfs storage and a loopback-only port, then stop it after testing. Never mount the application's data directories. A clean test failure must be fixed or reported, not hidden with a skip or synthetic claim of model integration.

RAG regression verification: `& .\.venv\Scripts\python.exe -B rag-llm/src/test_phase3_security.py` from project root, with offline model environment flags ? 17 passed. Tests isolate lock files and staged outputs in temporary directories.


## PR04 isolated profile verification

See [PR04_USER_PROFILES.md](PR04_USER_PROFILES.md) for exact environment/commands and final results. Use the original project-root .venv by absolute path in the isolated worktree. `test_profiles.py` uses real authentication and randomly named `lifora_pr04_test_*` Mongo databases; no application startup or seed hooks. Tests require explicit LIFORA_TEST_MONGO_URI. `test_profiles_browser.py` uses installed Chrome and production frontend assets with real synthetic logins; LIFORA_TEST_BROWSER=1 and LIFORA_TEST_CHROME opt in. LIFORA_TEST_SCREENSHOTS selects a synthetic screenshot destination.

Full run: 84 passed, no skips. Final affected-scope run: 34 passed, no skips. Frontend `node --test frontend/tests/*.test.js`: 9 passed; build passed. One installed Starlette/httpx deprecation warning remains. API/browser tests verify password session revocation, six-role self-service updates, phone/DOB validation, protected fields, relationship isolation and technician lifecycle. No new dependency is required.

## PR05 role and patient-isolation acceptance

See [PR05_ROLE_PERMISSIONS.md](PR05_ROLE_PERMISSIONS.md) for exact commands, results and corrected failures. Run from `HealthCopilot_pr05/backend` using the original project-root .venv by absolute path, with explicit synthetic MongoDB URI on localhost 27028, seed hooks disabled, offline model flags, and installed Chrome browser opt-in. Do not use application MongoDB or private FAISS files. Existing fixture databases are randomized and dropped only by their owning fixtures.

`test_permissions.py` checks real authentication, all-six-role reads/writes, owner/association/legacy/status/revocation rules, nested IDs, RAG authorization/error privacy, audit privacy, default-deny routes and concurrent Admin removal. `test_permissions_browser.py` uses real synthetic login tokens and built frontend assets for navigation/actions, multiple patients, delayed explanation/form isolation, revoked access and logout. PR01/PR02/PR04, deterministic emergency tests and offline report-worker restart tests remain in the full suite. `test_reports.py` now expects Admin medical denial and explicit synthetic patient ownership.

Frontend: `node --test frontend/tests/*.test.js` (11 passed); `npm run build --prefix frontend` (passed, 292 modules). Final full backend/integration/browser/worker suite: **109 passed, 0 failed, 0 skipped, 1 warning in 109.73 s**. Existing Starlette/httpx warning remains. Browser screenshots live under `docs/screenshots/pr05/`; these are synthetic records only. A test skipped because its Mongo/browser/model opt-in is absent is not evidence that feature passed.
