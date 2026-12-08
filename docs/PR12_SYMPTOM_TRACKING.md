## Finalization — 2026-12-08

Owner approved commit, push and PR creation. Fresh origin/main remains 9e891183868d08d6ca0649d9ae5bd463fd05215e. Scoped review of patient isolation, atomic history, recurrence and idempotency found no blocking issues; no code changed. `node --test frontend/tests/*.test.js` rerun with execution permission: **11 passed, 0 failed, 0 skipped** (403.5621ms). This resolves the earlier sandbox test blocker. Reused unchanged-code evidence: 121 backend tests passed (one existing Starlette/httpx warning) and frontend production build passed. Additive index/rollback requirements documented; no application DB access or production migration. Publication includes only the eleven intended source/test/documentation files, excluding local references and sensitive artifacts. Next: PR review and friend's frontend integration; merge requires separate approval. PR03 remains on hold; PR13 not started. Merged count remains4/20.

---
# PR12 symptom tracking

## Checkpoint 1: preparation complete
PR05/GitHub #4 verified merged at 2026-12-06T13:31:32Z; base 9e891183868d08d6ca0649d9ae5bd463fd05215e. Clean approved worktree HealthCopilot_pr12, branch feat/symptom-tracking. Four roadmap features verified merged. Original checkout and FAISS snapshots untouched. PR03 on hold; PR06-PR11 assigned to owner's friend; PR13 not started.

Next: implement and test caregiver-only episodes with atomic embedded observation history, optimistic versions and idempotency. No application DB access, production migration, installation or publication authorized.

## Checkpoint 2: backend implemented
New six-endpoint episode router, strict validation, caregiver write grants, embedded atomic history/version checks, idempotency and additive index migration. Legacy symptoms and frontend untouched. Next: targeted synthetic tests and relevant regressions.

## Checkpoint 3: implementation and verification complete (2026-12-07)
Fresh origin/main and GitHub PR #4 merge verified; base unchanged. Backend: 121 passed, zero failures/skips; frontend production build passed. Frontend unit execution blocked by sandbox; elevated retry declined. No commit, push or PR created. Next: owner review and friend's frontend integration.

## Architecture and permissions
New `symptom_episodes` collection; existing `symptoms` and other medical collections are unchanged. Central PR05 route policy plus explicit service checks require fresh active-account authentication and patient ownership/assignment before scoped queries. Caregivers create/update/resolve assigned patients' episodes. Patients read only their own; linked family and assigned doctors read only. Admin and Technician are denied. Revoked associations are rechecked on every request. Server controls actor, role, timestamps, version and `verification_status: unverified`; extra request fields are rejected. Observations are not diagnoses. Existing alerts, models, thresholds and RAG behavior are unchanged.

## API contracts
Prefix: `/api/v1/patients/{patient_id}/symptom-episodes`. Every request requires the existing Bearer authentication. Every POST additionally requires `Idempotency-Key` (8�128 ASCII letters, digits, underscore or hyphen); CORS permits this header.

| Method and suffix | Body / query | Result |
| --- | --- | --- |
| POST empty | EpisodeCreate below | 201 episode |
| GET empty | status=all/active/improving/worsening/resolved/ongoing; offset>=0 (max100000), limit1�200 (default50) | 200 episode array, newest updated first |
| GET /{episode_id} | none | 200 episode |
| GET /{episode_id}/observations | offset>=0; limit1�200 (default100) | 200 observation array, oldest first |
| POST /{episode_id}/observations | expected_version; changed status/severity/pain_score/temperature+temperature_unit and/or nonblank notes | 200 episode |
| POST /{episode_id}/resolve | expected_version, nonblank notes; optional resolved_at | 200 episode |

EpisodeCreate requires name (trimmed1�100), onset_at and severity (mild/moderate/severe). Optional category (trimmed1�80, default other), body_location (max100), side (left/right/both/not_applicable; default not_applicable), description/notes (max2000 each), occurrence_pattern (temporary/recurring/prolonged; default temporary), previous_episode_id (32 lowercase hex), pain_score (integer0�10), temperature (finite number), temperature_unit (C/F). Temperature and unit must be paired; clearing requires both null. Physically impossible temperatures below absolute zero and values above the technical cap 1,000,000 are rejected; clinically abnormal readings are retained. Boolean measurements are rejected.

Onset accepts YYYY-MM-DD or timezone-aware ISO datetime, from 1900 through now. Date-only means midnight UTC and approximate duration. Resolution requires an aware datetime no later than now, and no earlier than onset or creation; omitted resolution time uses now. expected_version is a positive integer. Ongoing statuses can change between active/improving/worsening; an unchanged submission without notes is rejected. Resolution is terminal. Recurrence creates a new episode optionally linked to a resolved episode of the same patient with onset at/after its resolution. No daily requirement, automatic improvement, diagnosis confirmation or notification logic.

Episode responses contain: episode_id, patient_id, name, category, body_location, side, onset_at, onset_precision (date/datetime), severity, pain_score, temperature, temperature_unit, description, notes, occurrence_pattern, status, reported_by, reporter_role, created_at, updated_at, resolved_at, verification_status, previous_episode_id, version, duration_seconds and duration_is_approximate. Optional absent values are null; timestamps are serialized ISO strings. History entries contain observation_id, kind (created/progress/resolved), version, reported_by, reporter_role, recorded_at and the observation snapshot. Creation snapshots include initial episode fields; progress/resolution snapshots include status, severity, pain_score, temperature/unit, notes and resolved_at. Internal Mongo ID and idempotency hashes are not returned.

Errors: 401 unauthenticated/invalid session; 403 role or patient scope denied; 404 missing episode within authorized patient scope (including mismatched nested identifiers); 409 stale version, reused key with changed payload, terminal episode, invalid recurrence or history cap; 422 invalid body/query/header, meaningless update or invalid resolution chronology. Existing safe error/audit infrastructure is reused. Do not log request bodies or authorization headers.

### Synthetic requests
Use a new key per logical action; preserve that key and identical body on retry.

Create (Idempotency-Key: synthetic-create-001):
```json
{"name":"Fever","category":"seasonal illness","onset_at":"2026-01-01","severity":"moderate","temperature":39.1,"temperature_unit":"C","notes":"Synthetic caregiver observation"}
```
Progress (Idempotency-Key: synthetic-progress-001):
```json
{"expected_version":1,"status":"improving","severity":"mild","temperature":37.8,"temperature_unit":"C","notes":"Synthetic follow-up"}
```
Resolve (Idempotency-Key: synthetic-resolve-001):
```json
{"expected_version":2,"notes":"Synthetic symptoms resolved"}
```
The create response supplies episode_id and version1; progress returns version2; resolution returns version3/status resolved and fixed duration. Use the returned episode_id in subsequent paths. For recurrence pass previous_episode_id from that resolved response in a new create request, with the new onset and a new key.

## Persistence, concurrency and retries
Embedded append-only history and current snapshot update in one atomic Mongo operation with expected_version. Concurrent distinct updates cannot silently overwrite history: one succeeds, stale requests return409. Fetch current state, review the conflict, then submit a deliberate update with current version and a new key. Identical concurrent retries produce one history entry. Creation uses deterministic internal _id uniqueness, independent of optional indexes. Keys are scoped to actor/patient for creation and actor/episode for observations; changed payload/operation with the same key is rejected. Retries return the latest episode snapshot, not a frozen original response. Explicit null and omitted fields have different fingerprints.

Indexes: unique (patient_id,episode_id), (patient_id,status,updated_at descending,episode_id), and (patient_id,updated_at descending,episode_id). History is bounded to1000 entries; one final resolution remains permitted. No API deletes or rewrites history. Duration uses onset to now while ongoing, onset to resolution once resolved.

## Frontend integration
Friend should add quick reporting form, active cards, progress and resolution actions, observation timeline and historical list. Patient/family/doctor views are read-only; only caregiver gets actions. Use `status=ongoing` for all unresolved cards; `status=active` is an exact filter. Store returned version, paginate lists/history, handle401/403 by clearing sensitive state and409 by refresh/review. Preserve submission keys across retries; reset them for new actions. Render free text as text, not raw HTML. Reuse PR05 patient-switch/logout isolation. Existing legacy frontend is unchanged and does not yet display these new episodes. No new screenshots/browser flows were produced.

## Verification
Working directory: HealthCopilot_pr12/backend. Existing interpreter: `D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe`. PowerShell environment:
```powershell
$env:PYTHONUTF8='1'
$env:MONGO_URI='mongodb://127.0.0.1:27028'
$env:MONGO_DB='lifora_pr12_unused'
$env:LIFORA_TEST_MONGO_URI=$env:MONGO_URI
$env:SEED_DEMO_DATA='false'
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
& 'D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe' -B -m pytest tests/test_symptom_episodes.py tests/test_permissions.py tests/test_profiles.py tests/test_account_registration_schemas.py tests/test_core.py tests/test_emergency_rules.py tests/test_emergency_state.py -q -p no:cacheprovider --tb=short
```
Result: **121 passed, 0 failed, 0 skipped, 1 warning in64.62s**. Existing Starlette/httpx TestClient deprecation warning; no dependency changes. Random disposable synthetic Mongo databases only; fixtures clean their databases. Tests cover common/custom symptoms, validation/mass assignment, lifecycle/duration/recurrence, atomic competing updates, idempotency, history immutability, all role permissions, revoked scope, nested cross-patient isolation, indexes, CORS and PR05/profile/registration/emergency regressions.

From worktree root: `npm --prefix frontend run build` passed (292 modules,5.64s), using a junction to existing installed dependencies. Initial `node --test frontend/tests/*.test.mjs` discovered0 tests (wrong extension; not a pass claim). Corrected `node --test frontend/tests/*.test.js` failed to start3 test files with sandbox spawn EPERM; elevated retry was declined. No frontend unit success is claimed for this run. Browser/report-worker/model suites were not rerun because those paths were unchanged; prior PR05 evidence remains in its handoff.

## Migration, rollback and limitations
No application database accessed or production migration executed. Additive index plan: from backend run existing Python `-B -m app.migrate_symptoms` (prints names without importing database). After explicit deployment approval and backup, use `--apply` against the approved target; it creates indexes only and never removes conflicting data. Existing episodes require no transformation. Rollback by deploying the prior code; retain the collection and indexes for historical recovery, never drop medical records automatically.

Limits: date-only duration is approximate UTC; same-day recurrence after a timed resolution needs a precise onset. Retrospective resolution before episode creation is not supported. Pagination can shift during concurrent updates; history has the stated cap. Different keys can create semantically duplicate episodes; idempotency protects retries, not clinical deduplication. New symptoms are not yet surfaced by the legacy UI or RAG. PR13 analytics, PR16 clinical verification and PR18 notifications remain future work.

Changed implementation files: backend/app/main.py, permissions.py; new symptom_schemas.py, symptom_episodes.py, migrate_symptoms.py and backend/tests/test_symptom_episodes.py. Documentation: this file plus PROJECT_PROGRESS.md, DEVELOPMENT_ROADMAP.md, TESTING_GUIDELINES.md and GITHUB_ACHIEVEMENTS.md. Local AGENTS/master/workflow reference copies remain untracked and unstaged.

Manual integration checklist (not executed): exercise caregiver create/progress/resolve/retry; verify read-only patient/family/doctor views; verify401/403 state clearing and patient switching; review conflicts; inspect history and recurrence; confirm legacy emergency alerts remain visible. Approval remains required before publication/deployment.
