# PR17 — Medication Management and Adherence Tracking

## Scope and preparation

Backend-only PR17 in `D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_pr17`, branch `feat/medication-management`, based on freshly fetched origin/main `49243c5` (GitHub #9 merge of PR16, implementation `9cc699a`). Nine roadmap features merged: 01, 02, 04, 05, 12, 13, 14, 15, 16. Initial checkpoint was unstaged/uncommitted/unpublished; owner has now approved finalization/publication (see finalization record below). PR03 stays on hold; PR18 is not implemented. Original checkout source, owner changes and restricted FAISS snapshots remain untouched. Its stale local main was not advanced. Both UI-reference PDF pages were rendered/reviewed; no frontend source changes.

No production database access/migration, package installation, actual notifications, AI/model/RAG/hardware changes or emergency-threshold changes. Existing root `.venv`, frontend dependencies and synthetic MongoDB infrastructure reused. Docker was stopped; installed Docker Desktop and existing `lifora-pr02-test-api` were started. Metadata verified loopback port 27028, tmpfs data/config directories, no mounts. Application MongoDB container was not started.

## Existing compatibility findings

Existing `medications` uses name, dosage_text, schedule_text, notes, creator/source and active. Existing `medication_events` mixes caregiver and medicine-box events. Neither supplies verified versioned prescriptions or validated scheduled adherence. PR05 already restricts legacy medication creation to patient/family/doctor and event writes to caregivers; no legacy prescription-edit/delete endpoint was found.

Legacy POST `/medications` retains its free-text contract and creates unverified records even for doctors. GET `/medications` retains active legacy entries and safely projects new structured entries without private histories/commands/adherence. Legacy rows are returned as `category=legacy_unverified`, `verification_status=unverified`; a historical doctor label alone is not reliable verification metadata. Stored legacy rows are not changed.

Legacy POST `/medications/{id}/events` remains available for old records, adding source=legacy_caregiver_report and scheduled_adherence_verified=false. It returns 409 for structured records, directing clients to occurrence reporting. This intentional compatibility restriction closes a bypass of structured schedule validation. Legacy events remain readable but never count toward PR17 adherence/streaks.

New `/medication-records` APIs share the existing `medications` collection with `schema_version=2`. Separate paths preserve the old free-text request shape; no records are silently copied, removed or promoted. Legacy data needs explicit human-reviewed structured re-entry; units, schedules and doctor verification cannot safely be inferred. Frontend integration must retain the legacy view.

PR04 profiles/ownership and PR05 session/role/current associations are reused. PR12/13 episodes, PR14 monitoring, PR15 measurements and PR16 clinical history remain independent. Optional PR16 condition_id must resolve under the same patient; linking never verifies a personal medication or changes the diagnosis. PR16 already references previous clinical modules. No symptom, pain score, physiological reading or confirmed diagnosis automatically creates/changes a prescription.

The current UI uses free-text medication forms and legacy event buttons. Later integration must use structured checklists for structured records, show source labels and hide/defer medicine-box controls. Box opening is not Taken. Hardware routes and ESP32 monitoring remain intact; software adherence has no hardware dependency.

## Storage, history and concurrency

A structured medication is one bounded MongoDB aggregate: current fields, immutable medication `history`, `adherence` map keyed by occurrence ID, private idempotency `commands`, and internal CAS `revision`. Medication `version` increments only for medication changes. Each adherence report has its own version. Every write advances revision.

A single `replace_one` filtered by medication `_id`, patient and prior revision atomically publishes a fully validated candidate. Contention rereads/revalidates up to 12 times, then returns 409. This protects concurrent reports/corrections and schedule changes without replica-set transactions. Built-in unique `_id` protects deterministic creates. Occurrence-keyed map plus CAS prevents duplicate active outcomes; no new unique index is required. No separately writable adherence collection exists.

Medication events retain version/action/reason/actor/role/time and full snapshot. Reports pin original medication version/dose/source/schedule and scheduled instant. Corrections append full report snapshots, preserving original caregiver/entry time. No deletion or history-edit APIs. API immutability does not protect against privileged direct DB writers; deployment credentials must be restricted.

BSON is checked before writes at 15 MiB, below MongoDB's 16 MiB limit. Capacity returns 409 with history intact; no truncation or archival workflow. Long-running records need an approved future archive/continuation design.

Idempotency creation scope is patient + category + authenticated actor + key. Mutation scope is medication + actor + key across actions/occurrences. Private fingerprints use validated/default-filled JSON. Identical retries return the current medication/report without appending events; changed action/body returns 409. Distinct keys against an already reported occurrence return 409. New keys do not detect semantically duplicate medicines. Every replay still checks current active account/token version/role/association/ownership.

## Categories, lifecycle and roles

| Role | Read | Personal management | Prescription management | Adherence |
|---|---|---|---|---|
| Patient | Own patient | Create/update/close | Denied | Read only |
| Family | Linked patients | Create/update/close | Denied | Read only |
| Caregiver | Assigned patients | Denied | Denied | Record/correct |
| Doctor | Assigned patients | Review only | Create/update/close | Read only |
| Admin | Denied | Denied | Denied | Denied |
| Technician | Denied | Denied | Denied | Denied |

Category is immutable: doctor_prescribed or self_reported. Verification is doctor_prescribed or non_doctor_verified. Prescriptions require prescription_source and authenticated prescribing doctor; personal entries record reporter/role and have null doctor/source. A doctor may independently prescribe after reviewing personal information; the original entry remains personal. Another currently assigned doctor can amend a prescription; original doctor and change actor remain traceable. Any currently linked patient/family member can manage the patient's personal records. Another assigned caregiver can correct a report with an audit reason.

Stored status: active, discontinued, completed. Derived applicability: upcoming before start; active during course; completed after inclusive end date; otherwise explicit terminal status. An elapsed active record is displayed as completed without a background write. Terminal/elapsed courses cannot be extended. Remove Medication means reasoned discontinuation, not deletion.

## Schedule semantics

Explicit installed IANA timezone is required. Existing tzdata supports UTC, Asia/Kolkata and America/New_York; no install needed. Local HH:MM is never implicitly UTC. Occurrence timestamps are UTC ISO with offsets. Administration inputs require offsets and millisecond precision or less.

| kind | Semantics |
|---|---|
| daily | Every local date; one or more explicit times |
| weekdays | Selected unique weekdays, Monday=0 to Sunday=6 |
| weekly | Exactly one selected weekday |
| interval | Every interval_days local dates, anchored at original start |
| as_needed | No times/weekdays/interval or scheduled obligations |

Times are unique/sorted, max 24/day. interval_days is 1–366 (calendar days, not elapsed hours). These are representation bounds, not clinical recommendations. Dose/optional strength are finite positive values with free-text explicit units; no invented clinical upper limits. Strength and unit must appear together. Medication name, form, route and units accept free text (liquids, tablets, capsules, injections, drops, etc.).

Start is inclusive local midnight; end includes the whole local date; null end is open-ended. Initial creation may explicitly describe a past course and accept retrospective reports; creation time still shows when entered. Start/timezone are immutable per identity to prevent reinterpretation; discontinue and create a new course to change them. Updates replace complete MedicationFields, so omitted optionals revert to defaults.

Changes/closure apply prospectively at server UTC time plus one millisecond, preserving an already reportable occurrence at the same millisecond. Old version applies before the next effective instant; new version at/after it. Future-start entries create no earlier obligations. No backdated schedule edits. End-date shortening cannot backdate completion. Discontinuation/explicit completion removes only future obligations; historical occurrences remain reportable.

Actual administration and entry time are distinct. Scheduled outcomes may be entered only once due; Taken additionally requires actual_at <= now, within historical course dates and before explicit closure. There is no invented clinical early/late grace threshold. Actual administration may differ from schedule, including late administration after an ordinary schedule change, while retaining the occurrence's original version. Late entry after discontinuation is valid for actual administration before closure.

DST overlap uses first occurrence (fold=0); nonexistent wall time shifts forward by the DST gap. If two wall times map to the same instant in a gap, they represent one occurrence. Clients must use returned resolved instants. Stable server time/timezone data are operational requirements.

## Adherence, corrections and missed days

Reported states: taken, missed, skipped, refused. not_recorded is derived only; no automatic report is created. Taken requires actual_at; other states reject it. Skipped requires a reason. All corrections require reason and positive expected report version. Entry time/original caregiver remain; updated_by/updated_at identify corrections.

Occurrence ID is SHA-256 of UTF-8 Python `json.dumps([medication_id,version,UTC_ISO_timestamp,"scheduled"])` with default separators. Clients copy the opaque ID/version/time from occurrences. Server regenerates and rejects fabricated times, wrong/foreign versions, other medication IDs, outside-course or not-yet-due events. Creation expected_version defaults to 0; it must remain 0. Updates/corrections use positive strict integers.

Optional PRN Taken reporting uses scheduled_at=null and the same ID algorithm with actual UTC time and `"prn"`. Actual time must belong to the selected active historical version. No PRN missed reports or scheduled counts. Limitation: PRN correction cannot change its identity-defining actual timestamp; errors need support review without deleting evidence. Scheduled corrections fully support outcome changes and corrected actual time.

For each medication identity, group applicable historical occurrences by original local date. A confirmed missed day requires every applicable dose explicitly reported Missed using latest valid outcomes. Taken (even one), skipped, refused, or unknown/incomplete completed scheduled days break the streak. An unfinished day cannot become confirmed before its last dose is due. Non-missed reports interrupt immediately even if another dose is still future; otherwise unfinished days remain pending until the last dose is due.

`confirmed_missed_scheduled_days` counts consecutive scheduled days; a no-dose day contributes nothing. Weekly/weekday/interval counts are not daily alert policy. Eligibility requires >=4 consecutive local calendar days entirely from daily schedule versions, current schedule still daily, and active applicability. Three is ineligible. Corrections, unknown/non-missed interruptions, irregular schedule changes and course closure can invalidate eligibility. Nothing is sent.

Full-course summary refuses >3660 inclusive dates or >20,000 occurrences with 422, never truncated current streaks or partial statistics. Range queries allow <=366 inclusive dates. Counts distinguish due scheduled states from all recorded outcomes (including PRN). Reporting completeness = recorded due scheduled outcomes / all due scheduled occurrences, null if denominator zero. No adherence percentage or fabricated 100% adherence is returned.

## API contracts

Paths relative to `/api/v1/patients/{patient_id}`. Bearer token required. Every new POST requires Idempotency-Key (8–128 ASCII letters/digits/underscore/hyphen). Unknown fields rejected. Client cannot set actor, verification, audit timestamps or medication version; actual/scheduled timestamps are explicitly validated inputs.

| Method/path | Input | Response |
|---|---|---|
| POST /medication-records/personal | MedicationFields | 201 medication |
| POST /medication-records/prescriptions | MedicationFields + prescription_source | 201 medication |
| GET /medication-records | offset, limit | Medication array, all lifecycle states |
| GET /medication-records/{id} | — | Medication |
| POST /medication-records/{id}/updates | expected_version, reason, medication: full MedicationFields | Medication |
| POST /medication-records/{id}/lifecycle | expected_version, reason, status: discontinued/completed | Medication |
| GET /medication-records/{id}/history | offset, limit | Chronological event array |
| GET /medication-records/{id}/occurrences | start/end local dates, offset, limit | {total,offset,items} |
| POST /medication-records/{id}/adherence | occurrence_id, medication_version, scheduled_at, status, actual_at?, reason?, notes?, expected_version=0 | 201 report |
| POST /medication-records/{id}/adherence/{occurrence_id}/corrections | expected_version, status, reason, actual_at?, notes? | Latest report |
| GET /medication-records/{id}/adherence | start/end occurrence local dates, offset, limit | {total,offset,items} |
| GET /medication-records/{id}/adherence/{occurrence_id}/history | offset, limit | Original and correction events |
| GET /medication-records/{id}/summary | — | Full-course summary |
| GET /medication-eligibility | offset, limit | {total,offset,items,errors,complete,as_of,next_offset} |

Offset defaults 0, range 0–100000. List/history limit default 50, max 200; occurrence/report ranges default 100, max 500; minimum 1. Medication lists sort by ID; events by version; occurrences by timestamp/ID; reports by local date/ID. Arrays without totals paginate until short/empty. Empty array is []; empty page has total=0,items=[]. Pagination never silently changes statistics.

Errors: 401 invalid/inactive/revoked session; 403 role/ownership/association denial; 404 scoped record unavailable; 409 stale version, duplicate occurrence, changed idempotency content, closed course, contention or capacity; 422 fields/reference/schedule/timestamp/occurrence/query bound. Foreign record details are not disclosed. Global no-store applies. Exact schemas are in FastAPI OpenAPI.

## Synthetic request/response examples

Doctor POST prescriptions (personal creation omits prescription_source):

```json
{"name":"Synthetic liquid medicine","generic_name":null,"form":"liquid","strength":5,"strength_unit":"mg/mL","dose":2.5,"dose_unit":"mL","route":"oral","schedule":{"kind":"daily","timezone":"Asia/Kolkata","times":["08:00","20:00"]},"start_date":"2026-12-08","end_date":null,"purpose":"Synthetic documented reason","instructions":"Synthetic clinician-entered instructions","condition_id":null,"prescription_source":"Synthetic clinic prescription"}
```

Medication response includes all default-filled input fields plus:

```json
{"medication_id":"returned-64-character-id","patient_id":"SYN-A","schema_version":2,"category":"doctor_prescribed","verification_status":"doctor_prescribed","prescribing_doctor":"doctor@example.invalid","reported_by":"doctor@example.invalid","reporter_role":"doctor","status":"active","active":true,"version":1,"effective_at":"2026-12-07T18:30:00+00:00","created_at":"2026-12-12T07:00:00+00:00","updated_at":"2026-12-12T07:00:00+00:00","updated_by":"doctor@example.invalid","applicability":"active"}
```

IDs in these examples are placeholders, not valid requests. Personal response instead has self_reported/non_doctor_verified, null prescription source/doctor, and the authenticated patient/family reporter. Detail/list excludes internal revision, commands, history and adherence. Medication history entries are `{version,action,reason,actor,actor_role,recorded_at,snapshot}`; snapshot omits derived applicability.

GET occurrences with `?start=2026-12-08&end=2026-12-08` returns two doses. Each has occurrence_id, patient_id, medication_id, medication_version, scheduled_at (08:00 Kolkata becomes 02:30 UTC), local_date, timezone, complete immutable medication_snapshot, status=not_recorded, due, null adherence_id and adherence_version=0. Copy returned IDs verbatim.

Taken POST adherence:

```json
{"medication_version":1,"occurrence_id":"COPY_RETURNED_64_HEX_CHARACTERS","scheduled_at":"2026-12-08T02:30:00+00:00","status":"taken","actual_at":"2026-12-08T02:40:00+00:00","notes":"Synthetic retrospective entry","expected_version":0}
```

For Missed, use status=missed and omit actual_at. Skipped needs a reason; Refused supports optional notes. Report response contains original occurrence fields/snapshot, adherence_id=occurrence_id, status/actual_at/reason/notes, version=1, recorded_at, recording_caregiver, updated_at and updated_by. Correction history is requested separately.

Correction POST:

```json
{"expected_version":1,"status":"taken","actual_at":"2026-12-08T02:40:00+00:00","reason":"Corrected accidental missed selection","notes":"Synthetic caregiver correction"}
```

Version becomes 2. Original recorded_at/recording_caregiver remain; updated metadata identifies correction. History is `{version,actor,actor_role,recorded_at,reason,snapshot}` per report version.

Discontinue POST lifecycle:

```json
{"expected_version":1,"status":"discontinued","reason":"Synthetic doctor-documented discontinuation"}
```

Update POST is `{expected_version:1,reason:"Reviewed instructions",medication:<complete MedicationFields>}`. Prescription source/category/doctor identity are not mutable fields; they remain preserved. A new independent prescription is required for different provenance. Earlier versions remain available.

Example summary for one daily dose over four completely reported Missed days:

```json
{"patient_id":"SYN-A","medication_id":"returned-id","medication_version":1,"applicability":"active","as_of":"2026-12-12T07:00:00+00:00","counts_due_scheduled":{"taken":0,"missed":4,"skipped":0,"refused":0,"not_recorded":0},"counts_recorded_all":{"taken":0,"missed":4,"skipped":0,"refused":0},"confirmed_missed_scheduled_days":4,"streak_start_date":"2026-12-08","latest_confirmed_missed_day":"2026-12-11","last_recorded_administration":null,"notification_eligible":true,"eligibility_event_id":"returned-stable-hash","policy":"four-confirmed-daily-calendar-days-v1","history_complete":true,"historical_streaks":[{"start_date":"2026-12-08","end_date":"2026-12-11","scheduled_days":4}],"reporting_completeness":1.0}
```

Completeness 1.0 means every due dose was reported; it does not mean any dose was taken. counts_recorded_all includes PRN administrations; counts_due_scheduled excludes PRN. Historical streaks include the current run, if any. On changing daily to PRN, historical daily missed evidence remains visible but cannot produce PRN eligibility/new scheduled days.

## PR18 backend handoff

Use authenticated patient-scoped GET `/medication-eligibility`, or backend `medication_schedule.summarize(row, now)` after equivalent authorization and a fresh consistent medication read. Results include patient/medication/version, streak/start/latest date, eligibility, as_of and stable event ID. Event ID hashes `[patient_id,medication_id,streak_start_date,"four-confirmed-daily-days-v1"]`. It excludes changing version/streak length so one continuous eligible run does not produce repeated candidates.

Ineligible entries are intentionally returned to invalidate previously eligible records. PR18 must recompute before delivery, reconcile disappearing/changing IDs after correction/closure, and deduplicate the same continuous event. A later distinct run gets a different start/ID. Query-limit failures must block candidate generation, never imply eligibility.

Recipient routing is deferred: query existing active/approved users with role family_member/doctor and current patient_ids containing the patient, recheck PR05 association access, then use verified contact/preferences. Do not use historical prescribing doctor, stale pending patient_contacts invitations, reporter IDs or cached recipients as authorization. No contact data is exposed here. PR17 writes no alerts, jobs, email/SMS/WhatsApp messages or background notification candidates.

PR19 can use these structured source/lifecycle/snapshot/report/correction fields after the same access checks. Missing reports remain unknown. No AI can prescribe, alter dose or infer Taken; no AI/RAG/FAISS files changed.

## Frontend handoff — integration deferred until PR06–PR11 review

- Patient: own patient scope; current/upcoming/history lists with explicit doctor/personal/legacy labels. Personal creation and full-field versioned editing; Remove maps to reasoned discontinuation. Prescription/adherence are read-only.
- Family: linked patient selection; personal management and read-only summaries/history. Show unknown counts separately. Only notification_eligible represents the daily missed-medication indicator; do not use weekly scheduled-day counts as a daily alert.
- Caregiver: load medications then occurrences for the relevant dates in each medication timezone. Show future, due/not-recorded and reported states separately. Display historical dose/unit/form/route from occurrence snapshot, not current prescription. Use returned ID/version/time. Taken requires actual time/offset, Missed only when due, Skipped reason, Refused separate. Correction form includes expected adherence version and reason/history. Medication fields read-only. Medicine-box opening is not administration evidence.
- Doctor: explicit source-bearing prescription creation, full-field prospective change with reason/version, discontinuation/completion, version/effective-time history. Personal records are information only. Adherence/outcomes are read-only; no Taken/Missed controls.
- All: loading differs from empty/errors. 401 clears protected state and requests sign-in; 403 clears patient data and refreshes assignment; 404 clears stale record selection; 409 reloads current record/history before deliberate edit (never silently retry stale data); timeout retries identical key/body; changed intent gets a new key. Show 422 validation/window errors and capacity 409 explicitly.
- Abort pending requests and clear lists, drafts, occurrence IDs/snapshots, versions and keys on patient switch/logout. Discard stale responses for prior scope. Paginate lists fully before local filtering; never calculate full statistics from a partial page.
- Compute today's date separately in each medication timezone, not browser time. Occurrence date ranges support today's checklist and upcoming schedules. List all stored states and filter derived applicability for active/completed/upcoming screens. Keep legacy history visible. No reminder engine is introduced.

## Index/deployment and rollback

Database-free plan from `backend`:

```powershell
& 'D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe' -B -m app.migrate_medications
```

Executed successfully. Only optional `medications_patient_schema` index on patient_id/schema_version/medication_id; built-in MongoDB _id and document CAS provide required uniqueness. No data migration, startup index creation, required new unique index or package. `--apply` requires separate deployment approval/backup; tests applied only to their random synthetic databases.

Rollback retains all data/history. Reverting to old code blindly is unsafe: its legacy medication reader serializes entire structured aggregates. Keep PR17 safe public projection and structured-event guard, or disable those legacy endpoints before deploying older code over PR17 data. Review rollback under owner-approved deployment procedures. Optional index may remain. Never delete histories or downgrade prescriptions to editable unverified legacy records to roll back.

## Changed files

- backend/app/medication_schemas.py — validated commands.
- backend/app/medication_schedule.py — timezone/version scheduling and summaries.
- backend/app/medications.py — scoped APIs, CAS, idempotency, audit history.
- backend/app/migrate_medications.py — DB-free optional index plan.
- backend/app/main.py — router, safe legacy projection/event guard.
- backend/app/permissions.py — centralized capability/route registrations.
- backend/tests/test_medications.py — targeted synthetic tests.
- docs/PR17_MEDICATION_MANAGEMENT.md, PROJECT_PROGRESS.md, DEVELOPMENT_ROADMAP.md, TESTING_GUIDELINES.md, GITHUB_ACHIEVEMENTS.md.

## Actual verification commands and results

From isolated `backend`, using existing original root Python:

```powershell
$env:MONGO_URI='mongodb://127.0.0.1:27028'
$env:MONGO_DB='lifora_pr17_unused'
$env:LIFORA_TEST_MONGO_URI='mongodb://127.0.0.1:27028'
$env:SEED_DEMO_DATA='false'
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
& 'D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe' -B -m pytest tests/test_medications.py tests/test_profiles.py tests/test_permissions.py tests/test_symptom_episodes.py tests/test_chronic_pain.py tests/test_monitoring_configurations.py tests/test_periodic_measurements.py tests/test_diagnosis_review.py tests/test_emergency_rules.py tests/test_emergency_state.py -q -p no:cacheprovider --tb=short
```

Result: **224 passed, 0 failed/skipped, 1 existing Starlette/httpx deprecation warning, 192.50s** (44 PR17 cases +180 regressions). Final summary review added immediate non-missed interruption during a partially future day and counts_recorded_all. Only affected PR17 suite rerun:

```powershell
& 'D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe' -B -m pytest tests/test_medications.py -q -p no:cacheprovider --tb=short
```

Result: **47 passed, 0 failed/skipped, 1 existing warning, 55.81s**. **227 distinct backend tests verified**, not 271 distinct tests. Initial targeted run had 39 passes/1 failure (56.16s), exposing boolean weekday coercion; fixed with StrictInt. Schedule boundary review also preserves a due occurrence at the same millisecond as a change, rejects actual administration after closure, and disables daily eligibility for new irregular schedules. These fixes are covered by the successful runs.

Fixtures create/drop only random synthetic `lifora_pr04_test_*` databases and bypass application lifespan/seed hooks. Controlled PR17 clock tests include source/role matrix, historical conditions, multiple daily/weekly/interval/PRN, future/end/closure, historical snapshots/late entries, duplicate concurrent submissions/corrections, partial/unknown/refused/skipped breaks, fourth-day eligibility, stable IDs and correction invalidation, revoked account/session/association/ownership, BSON guard, timezone/DST, legacy compatibility, empty/pagination/window limits. Affected emergency tests passed unchanged.

Frontend checked once from worktree root:

```powershell
node --test frontend/tests/*.test.js
npm --prefix frontend run build
```

**11 passed, 0 failed/skipped, 249.7016ms**; production build **passed, 292 modules, 6.53s**. Npm printed an available-update notice; no upgrade/install performed. No UI/browser/E2E acceptance claimed. AI, hardware and report-worker suites were not repeated.

OpenAPI generation, registration of every APIRoute in the default-deny permission map/public allowlist, and database-free index plan passed. Final scoped whitespace/diff and original-checkout preservation checks are recorded in progress.

## Known limitations and manual acceptance

Frontend integration pending; no actual delivery, automatic medication advice or clinical efficacy claim. Legacy records require explicit review/re-entry; no automatic conversion. Calendar-day custom intervals only, fixed start/timezone, documented DST handling. Bounded histories/full summaries without archival; PRN timestamp corrections need support review. Irregular schedules have scheduled-day metrics but no automatic daily eligibility. Database backup/durability policy remains deployment responsibility.

- [ ] Owner review six-role own/linked/unlinked/revoked-access flows.
- [ ] Frontend verify prescription/personal/legacy source labels and retained legacy list.
- [ ] Verify liquid/drop/tablet units, timezone, multiple daily/weekly/interval/PRN schedules.
- [ ] Verify future start, inclusive end, prospective changes, completion/discontinuation.
- [ ] Verify retrospective actual vs entry time and immutable historical dose/version.
- [ ] Exercise retries, changed-key-content conflicts, stale versions and correction history.
- [ ] Confirm three missed days ineligible/four eligible; partial/unknown/non-missed interrupts; medication identities independent.
- [ ] Verify corrections/closure invalidate eligibility; continuous streak ID stable; no messages sent.
- [ ] Verify weekly metrics never imply daily alerts and PRN has no scheduled misses.
- [ ] Test loading/empty/errors/pagination and patient-switch/logout clearing after UI integration.
- [ ] Separately approve deployment/index operation and review safe rollback projection requirements.


### Final review ? 2026-12-12

Removed two unused non-route entries from the endpoint permission map; all endpoint values resolve to named centralized capabilities. Focused `tests/test_permissions.py::test_route_coverage_and_default_deny -q -p no:cacheprovider --tb=short` recheck: **1 passed**, one existing warning, 3.31s. This is a repeated regression, not an additional distinct test. No functional route grant changed. Scoped `git diff --check` passed. Original checkout status matches preflight, including the pre-existing documentation/reference changes and snapshot ACL-related apparent deletions. Nothing staged. Only the twelve intended PR17 source/test/documentation files remain changed/untracked; temporary PDF renders were removed. Disposable `lifora-pr02-test-api` stopped after testing (container retained); Docker Desktop remains running. No application database container was started.


## Publication review and individual-summary failures - 2026-12-12

Latest fetched origin/main `49243c53a35b7d9177bd01786874b8d6a20fb362` matches feature base. Owner authorized staging/commit/push/PR, not merge. Reviewed all named security, scheduling, concurrency and eligibility concerns. No blocking issue remains after the per-record eligibility fix below.

Reader inventory: main.list_medications uses the safe structured public projection; medication-records list/detail use it too; history/report/occurrence APIs return intentional clinical snapshots, not commands/revision metadata. main.log_medication_event rejects schema_version=2 for every legacy event type (including box_opened/refill). main.list_medication_events reads the separate legacy/device event collection, never medication aggregates. main.store_vital writes a box_opened observation only and never mutates medication/adherence or marks Taken. Device ingest calls that path; device alert-state reads emergency status, not medication documents. Seed only counts medications and inserts legacy synthetic entries if empty; database init creates indexes only. Frontend App.jsx reads the legacy projection and is still awaiting structured UI integration; existing buttons cannot bypass server guards. No other tracked application medication-collection reader was found. No hardware behavior was changed. Regression checks prove private keys are absent from structured and legacy reads and the medication aggregate is byte-for-byte unchanged by a synthetic box-open observation.

### Eligibility page failure contract (supersedes the older page-level limit behavior)

Individual GET /medication-records/{id}/summary continues to return 422 for the documented date/occurrence limits. GET /medication-eligibility returns 200 with valid summaries in items and known limit failures in errors; it does not silently suppress unrelated eligible medications. Example partial response:

```json
{"total":2,"offset":0,"items":[{"medication_id":"healthy-id","notification_eligible":true,"eligibility_event_id":"stable-event-id"}],"errors":[{"patient_id":"SYN-A","medication_id":"oversized-id","medication_version":1,"code":"summary_limit_exceeded","status_code":422,"notification_eligible":null,"eligibility_event_id":null}],"complete":false,"as_of":"2026-12-12T07:00:00+00:00","next_offset":null}
```

The item above is abbreviated; successful items retain the full summary contract. complete describes the requested page, not the entire patient. total counts all structured medications, including failed summaries. next_offset counts records examined (successes plus failures), so an all-error page still advances; null means no next page. Consumers must follow next_offset, not stop when items is empty. One as_of timestamp is shared by the page. Normal/empty pages have errors=[] and complete=true. Only the scheduler's known 422 limit errors are isolated; unexpected errors are propagated, never disguised as ineligible.

PR18 must process valid items independently, enumerate every page, and record/retry/escalate each errors entry as unknown/unresolved. It must not generate a notification for an errored medication, infer zero misses, mark its previous candidate invalid, or cancel its prior event solely because summary evaluation failed. Defer decisions for that medication until a successful fresh summary is available; other successfully evaluated medications can continue through their usual authorization/deduplication policy. A successful notification_eligible=false is an actual eligibility result and can invalidate an older candidate; null from errors is not equivalent. If the whole request fails unexpectedly, preserve prior state as unresolved and retry rather than marking all medications ineligible. These are interface obligations only; no PR18 delivery/queue implementation is added.

### Safe rollback requirements

There is **no required schema/data migration** and no new required unique index; MongoDB _id and aggregate CAS provide correctness. Optional index plan remains additive. Retain all structured records and audit history during rollback. Before any older backend is deployed over PR17 data, retain the safe schema_version=2 medication projections and legacy structured-event rejection guards, or disable the affected read/write endpoints. The older raw legacy serializer would expose internal history/adherence/command metadata; its unguarded legacy event route would accept unvalidated events for structured records. The frontend deferral does not make those unsafe endpoints acceptable. Restore full PR17 APIs before resuming structured writes; never downgrade or delete records to make an old reader work. Deployment/rollback operations require separate owner approval.

### Finalization tests

Reused unchanged-code evidence: 227 previously verified backend tests, 11 frontend tests, build passed (292 modules). Only the affected medication suite was run:

```powershell
# Existing synthetic environment variables and original .venv, from isolated backend:
& 'D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe' -B -m pytest tests/test_medications.py -q -p no:cacheprovider --tb=short
```

50 passed, 1 failed, 1 existing warning, 67.02s. Failure was the new test bound (4 occurrences) excluding the healthy course's fifth, upcoming occurrence; changed test bound to 5, leaving the two-dose course oversized. No production-code change needed for that failure.

```powershell
& 'D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe' -B -m pytest tests/test_medications.py -k 'eligibility_isolates or eligibility_does or structured_readers' -q -p no:cacheprovider --tb=short
```

4 passed, 47 deselected, 0 failed/skipped, 1 existing warning, 6.45s. Thus 51 distinct PR17 cases have passing evidence, plus 180 unaffected backend regressions = 231 distinct backend cases. No frontend/build repeat. No production DB access, installation or notification. Final publication checks include explicit path staging, staged diff review and git diff --check; no sensitive/unrelated paths authorized. Next: PR/CI review and separate owner merge decision. PR03 remains on hold; PR18 not started.
