## Finalization - 2026-12-09

Owner approved commit, push and PR creation. Latest origin/main verified at2b59e64e7b136f3704560403389953c17815407b; its changes since the PR15 base are README-only and outside this feature. Scoped review found no blocking patient-isolation, caregiver-permission, idempotency, immutable-snapshot, version-selection, schedule-boundary or unit/version-trend issue. Concurrent doctor edits cannot rewrite the snapshot selected by an in-flight measurement; active edits use the documented period boundary and deactivation/reactivation histories remain preserved. Existing sensor ingestion/emergency behavior is unchanged. No implementation changes: reused111 backend passes,11 frontend passes and successful build; one existing dependency warning. No required schema/data migration; optional performance indexes remain separately approved deployment work. Only twelve intended files are included; local references and sensitive artifacts excluded. Next: PR review and frontend integration; merge requires separate approval. PR03 on hold; PR16 not started. Merged count remains7/20.

### Explicit follow-up limitations
UTC scheduling only; dashboard schedule history is bounded to the currently applicable version and at most200 periods; trends require at most5000 measurements per selected window. There is no measurement correction, amendment, voiding or supersession workflow. Erroneous entries currently remain in history, comparisons, trends and completion states; submitting a replacement does not invalidate the original. A future authorized audit-preserving correction design must define how derived statistics/completion states treat superseded entries. Do not delete or silently overwrite records as a workaround.

---
# PR15 periodic measurements

## Checkpoint 1 - preparation, 2026-12-09
GitHub PR #7 confirmed MERGED at2026-12-08T17:52:36Z; latest origin/main f77d82e8b2d34c3506f09ed7adad29ead06084b2. Approved isolated HealthCopilot_pr15, feat/periodic-measurements, initially clean. Seven features merged. Original checkout preserved; PR03 on hold.

## Checkpoint 2 - backend implemented
Added append-only measurements with pinned configuration snapshots, actual values/range comparisons, scoped history/latest/trends, UTC version-aware schedules and optional index plan. Existing sensor ingest/emergency logic untouched. Next: targeted synthetic tests and compatibility checks.

## Checkpoint 3 - verification complete, 2026-12-09
Final PR15 suite19 passed; unchanged PR05/PR12/PR13/PR14 compatibility92 passed:111 distinct backend tests verified. Frontend11 passed; production build passed. One existing Starlette/httpx warning. No outstanding failures/skips. Next: owner review and friend's frontend integration. No staging, commit, push, PR or merge.

## Architecture and security
New append-only `periodic_measurements` collection integrates with immutable PR14 configuration history. Existing vitals/sensor ingestion, PR12/PR13 observations and emergency rules are unchanged. Every measurement stores measurement_id, patient_id, configuration_id/version, complete configuration_snapshot, canonical parameter_id/context, component values/units, measured_at, entered_at, recorded_by, source, notes, descriptive range_comparisons and period snapshot (or null for as-needed). No record editing/deletion endpoints.

Central PR05 permissions plus explicit checks precede every patient-scoped query. Only assigned active caregivers submit; patients read own records, linked family/assigned doctors/caregivers read authorized records. Admin/Technician denied. Associations and account state are checked each request. Caller cannot assign patient/actor/timestamps/snapshot/period. Actual source must match configured manual/laboratory/device source; continuous_sensor configurations are rejected for entry and retain existing ingestion.

Creation uses SHA256(patient,actor,idempotency key) as Mongo _id and measurement_id; Mongo's built-in uniqueness prevents racing retries without a required migration. Same key/normalized request returns the same saved representation; changed request409. Different keys intentionally allow repeated readings in one period. Idempotency is not semantic duplicate detection. A single immutable configuration snapshot read defines submission context; a concurrent doctor edit cannot rewrite a saved measurement. No transactions or new dependencies required.

## Scheduling rules (implemented)
- UTC is the scheduling timezone; input measurements require an explicit timezone offset and normalize to UTC. Actual measured_at determines its period, never entered_at. Dates are ISO; period boundaries are half-open `[start,end)`.
- First configuration starts at its doctor-authored effective_date00:00UTC, allowing retrospective entry from that date. No implicit readings are created for prior periods. Future measurements rejected; late entries are permitted only under the version active at actual measurement time, even if currently inactive.
- Daily/weekly/biweekly are1/7/14 elapsed UTC days; monthly/quarterly are1/3 calendar months. Custom hours/days/weeks/months use the configured integer interval. Calendar arithmetic stays anchored to the original effective day: Jan31 -> Feb28(or29) -> Mar31, without cumulative month-end drift. UTC eliminates daylight-saving shifts. Unrepresentable calendar boundaries return422 rather than guessing.
- Active-to-active edits become applicable at the next old-frequency boundary at/after both the edit timestamp and new effective date. Exactly-on-boundary edits apply there. The previous period and its recorded completion remain intact. As-needed old versions have no boundary delay. Later edits supersede versions still pending activation, without deleting their PR14 history snapshots.
- Explicit deactivation suppresses current reminders immediately; recording after its applicability cutoff is rejected. Existing measurements/period snapshots remain intact. Reactivation starts no earlier than its edit/effective time; its first period can be partial. Future-effective configurations are upcoming, not due/overdue. No new due requirements are emitted for inactive configurations.
- As-needed has no automatic due/overdue/next schedule. Current/previous period states are derived, never persisted as duplicate reminder rows. Stable period_id hashes configuration_id/version/start.
- A period with an actual saved measurement is completed. Otherwise, a started period is due until its end, then overdue. Upcoming period metadata describes the next applicable periodic version. Late entry can complete its past period but cannot satisfy the current one. No interpolation, assumed improvement or missing-reading fabrication.
- Schedule returns current period and up to lookback_periods(default30,max200) recent periods of the currently applicable version, plus next/upcoming period, last actual measurement and has_older_periods. Top-level status is completed if current complete; otherwise overdue if any returned period overdue, else due. Older overdue entries remain explicit even when top-level completed. This is a bounded dashboard view, not an exhaustive historical reminder ledger. Earlier-version completions remain in saved measurement period snapshots/history; no external notifications/escalations until PR18.

## Validation, comparisons and trends
Values must exactly match all configured component identifiers and units; finite numeric values only (no bool/string/NaN/infinity). Abnormal finite values, including extreme values, are retained. No universal medical limits or unit conversions. Comparison uses each saved version's optional reference_range: within_configured_range/below_configured_range/above_configured_range/no_configured_range. Equality is within range; absent lower/upper bounds are open. These are descriptions, not diagnoses; monitoring_thresholds do not affect emergency alerts.

Trends require one configuration identity (therefore one parameter/context) and group by configuration_version and component. Different units, ranges, structures and sources are never merged across versions. Systolic and diastolic are separate series. Statistics are actual point count/minimum/maximum/arithmetic average/latest; no time weighting or daily gap filling. Actual measured timestamps determine ordering; measurement_id breaks ties. Missing data produces no series/points, not zero. More than5000 records in a requested trend window returns422 requiring a narrower window, never silently truncates statistics.

## APIs
Prefix `/api/v1/patients/{patient_id}`; Bearer authentication required everywhere. POST also requires Idempotency-Key (8-128 ASCII letters/digits/underscore/hyphen).

| Method/path | Inputs | Response |
| --- | --- | --- |
| POST /periodic-measurements | Create body below | 201 immutable measurement |
| GET /periodic-measurements | optional configuration_id,parameter_id,context,start,end; offset0-100000; limit1-200(default50) | 200 array, measured_at descending then measurement_id |
| GET /periodic-measurements/{measurement_id} | none | 200 saved measurement |
| GET /periodic-measurements/latest | required configuration_id | 200 latest actual measurement or null |
| GET /periodic-measurements/trends | required configuration_id; optional start/end | 200 grouped trends |
| GET /monitoring-schedules/{configuration_id} | lookback_periods1-200(default30) | 200 derived schedule |

Date filters use timezone-aware ISO timestamps, start inclusive/end exclusive; start must precede end. Parameter/context filters are exact canonical values from PR14, not human labels. Configuration_id/measurement_id are64 lowercase hex on creation. Configuration version is a positive integer; source manual/device/laboratory; notes optional max2000. Actual measured_at must be timezone-aware, year>=1900 and not future. Units max32 and exact match; values dictionary1-16 configured components. All extra body fields rejected.

Measurement response fields are the stored public fields described above; internal _id/fingerprint never exposed. Timestamps serialize as ISO strings. period includes period_id, configuration_id, configuration_version, start,end,timezone. configuration_snapshot includes the original PR14 version's structure, units, ranges, frequency, effective_date and author metadata.

Trend response: `summary_kind: calculated_from_recorded_measurements`, groups array; each group has configuration_version, configuration_snapshot and components keyed by identifier. Each component has unit, points (`measurement_id,measured_at,value`), count,minimum,maximum,average,latest(point). Empty data returns groups[].

Schedule response: configuration_id,timezone,as_of,last_measurement(or null),current_period(or null),upcoming_period(or null),next_scheduled_at(or null),periods[],has_older_periods,status. Period states add status to period metadata. Status may be upcoming/due/overdue/completed/inactive/as_needed. New UI should use current_period.configuration_version to obtain the applicable PR14 history snapshot, which may differ from the latest pending edit. For retrospective entry select the historical version according to applicability rules; conflicting selection returns409 for review. No frontend must assume current configuration units applied to historical observations.

Errors:401 unauthenticated/inactive session;403 role/patient-scope denied;404 nested resource unavailable;409 changed idempotency payload or wrong/inactive version at measurement time;422 invalid measurement/filter/calendar/source/structure/unit, continuous-sensor misuse or oversized trend window. No medical payload/credentials are logged. Resource queries remain scoped to authorized patient even when supplied IDs belong elsewhere.

### Synthetic examples
Use PR14 to create only needed configurations; hypertension-only patients need not have glucose fields. Examples require real returned synthetic configuration IDs, not the placeholder below.

POST /periodic-measurements, Idempotency-Key: synthetic-bp-001:
```json
{"configuration_id":"<64-hex ID from PR14>","configuration_version":1,"values":{"systolic":{"value":145,"unit":"mmHg"},"diastolic":{"value":88,"unit":"mmHg"}},"measured_at":"2026-12-09T09:00:00+05:30","source":"manual","notes":"Synthetic observed measurement"}
```
The stored measured_at is2026-12-09T03:30:00+00:00; entered_at is server entry time. This example is not a clinical threshold recommendation.

Single-value glucose/thyroid/HbA1c/weight/custom: use the relevant PR14 ID/version, its exact component identifier/unit/source, e.g. `"values":{"value":{"value":5.5,"unit":"configured-unit"}}`. Multi-value custom parameters submit every configured component. Fasting/random/post_meal are taken from the configuration, not editable submission fields. Device source means caregiver transcription for a periodic configuration; it does not implement ESP32 ingestion.

GET history: `/periodic-measurements?parameter_id=glucose&context=fasting&start=2026-12-01T00:00:00Z&end=2027-01-01T00:00:00Z&limit=50&offset=0`. GET trends: `/periodic-measurements/trends?configuration_id=<id>&start=2026-12-01T00:00:00Z`. GET dashboard state: `/monitoring-schedules/<id>?lookback_periods=30`.

## Frontend handoff (pending implementation)
Caregiver dynamic form loads assigned patient's PR14 periodic configurations, applicable version snapshot and component units. Render only selected patient parameters. Record actual timestamp with explicit offset; preserve key/body across retries; new logical reading gets new key. On409 refresh/review the applicable historical version. Patient/family/doctor views are read-only; no patient/family Add Reading. Cards show current state, next scheduled time, explicit older overdue periods and limited-history flag. Iterate patient configurations to fetch their schedule endpoints. Family graphs use grouped actual points with separate version/unit series and separate BP components. Doctor review shows saved ranges and original source/context, not current ranges substituted onto history. Reuse PR05 logout/patient-switch clearing and401/403 handling. No dashboard files changed and no new browser/E2E integration is claimed.

## Tests and exact commands
Existing interpreter and dependencies reused. Docker Desktop was initially stopped; started to use existing lifora-pr02-test-api. Container verified stopped, no mounts, tmpfs data/config, loopback27028. Tests use random disposable synthetic databases; fixtures clean their own data.

Working directory HealthCopilot_pr15/backend:
```powershell
$env:PYTHONUTF8='1'
$env:MONGO_URI='mongodb://127.0.0.1:27028'
$env:MONGO_DB='lifora_pr15_unused'
$env:LIFORA_TEST_MONGO_URI=$env:MONGO_URI
$env:SEED_DEMO_DATA='false'
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
& 'D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe' -B -m pytest tests/test_periodic_measurements.py tests/test_monitoring_configurations.py tests/test_chronic_pain.py tests/test_symptom_episodes.py tests/test_permissions.py -q -p no:cacheprovider --tb=short
& 'D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe' -B -m pytest tests/test_periodic_measurements.py -q -p no:cacheprovider --tb=short
```
Combined:109 passed,1 failed,0 skipped,1 warning in106.29s. Failure was expected404 versus correct403 for a patient assigned another patient's ID but not its owner; corrected test expectation. Added upcoming-period/partial-reactivation handling and focused coverage. Final affected suite:19 passed,0 failed/skipped,1 warning in23.08s. The92 unchanged compatibility tests passed in combined run. Total111 distinct backend tests verified. Existing warning: Starlette/httpx TestClient deprecation. No model/report-worker/hardware suites rerun.

From worktree root: `npm --prefix frontend run build` passed292 modules in7.50s; `node --test frontend/tests/*.test.js` passed11,failed0,skipped0 in207.6225ms. These are unit/build checks, not new UI/browser integration. Existing node_modules reused by junction; no dependency installation. `git diff --check` passed.

Coverage: parameter/context structures, BP components and independent statistics, abnormal values, malformed/nonfinite values/units, range comparisons, concurrent idempotency, immutable versions/late entries, every frequency, month-end/leap-year/timezone, future/inactive/as-needed states, pending edits and reactivation, missing/completed periods, all roles/nested ownership/revocation, and prior feature compatibility.

## Indexes, deployment and rollback
No application DB access or production migration executed. New collection is additive; built-in _id uniqueness supplies idempotency correctness. Recommended additive indexes: measurement_patient_time(patient_id,measured_at descending,measurement_id); measurement_configuration_time(patient_id,configuration_id,measured_at descending,measurement_id); measurement_period(patient_id,configuration_id,period.period_id). Synthetic tests apply these only to disposable DBs.

From backend, existing Python `-B -m app.migrate_measurements` prints the plan without importing the DB. Only after separate approval/backup, `-B -m app.migrate_measurements --apply` targets the explicitly approved configured database and adds indexes. No existing records rewritten; no required schema/data migration. Do not run production commands during this task. Rollback deploys prior code while retaining measurements, indexes and all configuration histories; never drop clinical records. New API states are derived, so no reminder-state migration exists.

Changed files: backend/app/main.py, permissions.py; new measurement_schemas.py, measurement_schedule.py, periodic_measurements.py, migrate_measurements.py, backend/tests/test_periodic_measurements.py; this document plus PROJECT_PROGRESS.md, DEVELOPMENT_ROADMAP.md, TESTING_GUIDELINES.md, GITHUB_ACHIEVEMENTS.md. Local reference copies remain untracked/unstaged. HealthCopilot_current and FAISS snapshots preserved.

## Limitations and manual integration checklist
Finite PR14 embedded history limits remain. Schedules scan configuration history and up to200 periods per request; earlier-version/backlog reminders are not an exhaustive ledger. Trends require<=5000 readings per window. No unit conversion, semantic duplicate detection, medical diagnosis, timezone customization, notification delivery or alert escalation. Initial effective dates authorize retrospective entries; later edits apply at documented boundaries. Backend-only integration; future frontend must distinguish latest configuration from applicable version. Docker Desktop remains available; the synthetic test container is returned to stopped state.

Manual checks (not performed): caregiver enters actual single/multi-value reading; verify correct config/version and duplicate retry behavior; doctor edits units/frequency and old measurements remain unchanged; late entry completes only its original period; verify upcoming/due/overdue/completed/inactive/as-needed cards and month-end; confirm read-only patient/family/doctor views and cross-patient/logout clearing; render separate BP/unit/version graphs; confirm existing emergency alerts unchanged. PR03 on hold; PR16 not started. Owner approval required before staging/publication.
