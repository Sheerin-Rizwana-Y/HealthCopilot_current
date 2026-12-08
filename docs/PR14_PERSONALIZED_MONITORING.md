## Finalization - 2026-12-08

Owner approved commit, push and PR creation. Fresh origin/main verified at555cf40173fe97ccd997c5a16f948d2e9db56ce5. Scoped review found no blocking doctor-permission, patient-isolation, canonical-identity, duplicate/concurrency, history or BSON-budget issues. Immutable snapshots are addressable by configuration_id plus version for future PR15 references; PR15 must enforce patient scope and pin that version. The256KiB deactivation reserve exceeds bounded snapshot growth. New thresholds remain metadata only; existing emergency behavior is unchanged. No required migration or implementation changes. Reused92 backend passes,11 frontend passes and successful build; one existing dependency warning. Only ten intended files included, excluding reference copies and sensitive artifacts. Next: PR review and friend's frontend integration; merge needs separate approval. PR03 on hold; PR15 not started. Merged count remains6/20.

---
# PR14 personalized monitoring

## Checkpoint 1 - preparation, 2026-12-08
PR13/GitHub #6 MERGED at2026-12-08T15:18:48Z; verified latest origin/main555cf40173fe97ccd997c5a16f948d2e9db56ce5. Approved isolated HealthCopilot_pr14 on feat/personalized-monitoring; clean before instruction copies. Six features merged. Original checkout untouched; PR03 on hold; PR06-PR11 with friend.

## Checkpoint 2 - backend implementation
Added doctor-only versioned configurations and seven patient-scoped APIs, extensible components/frequencies, stable canonical identities and atomic embedded history. Existing sensor settings/emergency rules untouched. No new measurement submission, scheduling or symptom system. Next: synthetic tests and handoff.

## Checkpoint 3 - tested, 2026-12-08
Combined suite91 passed; after broadening non-glucose contexts and adding duplicate-creation race coverage, affected PR14 suite18 passed. Unchanged PR05/PR12/PR13 regressions74 passed:92 distinct backend tests verified. Frontend11 passed and production build passed. One existing dependency warning. No failed/skipped tests. Next: owner review and frontend integration; no commit/push/PR authorized.

## Architecture and storage
Existing monitoring_state, sensor ingest and emergency threshold settings were inspected; they are operational sensor state, not doctor-authored monitoring plans, and remain unchanged. New additive `monitoring_configurations` collection uses one document per patient/canonical parameter/context. Deterministic SHA256 identity is both _id and configuration_id; Mongo's built-in unique _id prevents duplicate creation even under races without a migration. Inactive configurations retain the same identity: update/reactivate them instead of creating replacements. No clinical diagnosis is inferred from selected parameters or reasons.

Document: configuration_id, patient_id, parameter_id, context, configuration (below), status, configuring_doctor (original author), updated_by (latest doctor), created_at, updated_at, version and internal history. Each history event preserves the full version snapshot plus doctor/action/recorded_at/version; internal idempotency hashes are not exposed. Updates atomically set current fields and append history under expected_version. No history editing/deletion API. History is bounded by BSON15MiB with256KiB reserved for deactivation; capacity failure409 retains all existing versions. PR15 must reference configuration_id AND version, or copy its exact snapshot, when recording measurements; never reinterpret historical measurements using today's configuration.

Central PR05 route policy and explicit service checks require active-account authentication and current patient scope before every query/write. Only assigned doctors write. Patient reads own requirements; caregiver/family/doctor read assigned/linked patients. Admin/Technician denied. Server controls identity, authors, timestamps, history and versions; extra fields rejected. Existing safe errors/audit infrastructure reused; no medical content logging added.

## API contract
Prefix `/api/v1/patients/{patient_id}/monitoring-configurations`. All requests require existing Bearer authentication. POST/PUT require Idempotency-Key (8-128 ASCII letters/digits/underscore/hyphen).

| Method/path suffix | Body/query | Response |
| --- | --- | --- |
| POST empty | MonitoringCreate | 201 configuration |
| GET empty | status=active(default)/inactive/all; offset0-100000; limit1-200(default50) | 200 configuration array, sorted configuration_id |
| GET /{configuration_id} | none | 200 configuration |
| PUT /{configuration_id} | expected_version and complete configuration | 200 updated configuration |
| POST /{configuration_id}/activate | expected_version | 200 configuration |
| POST /{configuration_id}/deactivate | expected_version | 200 configuration |
| GET /{configuration_id}/history | offset>=0; limit1-200(default50) | 200 history array, ascending version |

MonitoringCreate: parameter_id, optional context(default default), configuration, optional status(active/default or inactive). Identifiers are trimmed/lowercased; hyphens become underscores; pattern `[a-z][a-z0-9_]{0,63}`. Standard IDs: blood_pressure, glucose, hba1c, tsh, t3, t4, weight. Aliases bp, blood_glucose, body_weight, thyroid_tsh/thyroid_t3/thyroid_t4 normalize to those IDs. Custom IDs begin custom_. Glucose context must be fasting/random/post_meal; other parameters support named contexts such as default/seated/standing. Equivalent canonical ID/context cannot create another configuration, active or inactive. Custom semantic synonyms cannot be inferred: the frontend must reuse stable identifiers rather than inventing aliases.

Configuration fields:
- parameter_name: nonblank1-100; monitoring_reason: nonblank1-1000 (associated condition/reason; no diagnosis creation).
- category: continuous_sensor or periodic_measurement. Event-based symptoms/pain remain exclusively PR12/PR13; no duplicate configuration category.
- source: manual/device/laboratory. continuous_sensor requires device. This is descriptive configuration; it does not connect devices or change alerts.
- measurement_type: numeric (default); structure: single or multi.
- components:1-16 objects, each identifier (unique lowercase identifier), name(nonblank printable1-100), unit(nonblank printable1-32), optional reference_range and monitoring_thresholds. single requires1 component, multi requires2+. Blood pressure requires exactly systolic/diastolic with identical units; other standard parameters require single. Custom parameters support either structure.
- Bounds: `{lower: number|null, upper: number|null}`; at least one finite numeric bound, lower<=upper when both supplied. Booleans rejected. No clinical values are populated automatically; only an authorized doctor can submit them. Units/ranges are doctor-authored metadata, not automatic medical validation or unit conversion. Thresholds do not trigger existing emergency logic.
- frequency: kind daily/weekly/biweekly(every2weeks)/monthly/quarterly/as_needed/custom. Only custom requires interval(integer1-10000) and interval_unit(hours/days/weeks/months); other kinds reject those fields.
- clinical_instructions: optional text max2000, default empty.
- effective_date: ISO calendar date, year>=1900. Future dates permitted as metadata. Status is explicitly doctor-controlled; no automatic scheduling/activation or due-date computation occurs.

PUT is full replacement of mutable configuration, not partial PATCH. Send the complete reviewed configuration; omitted optional ranges/instructions reset to defaults. Parameter identity/context cannot change; a distinct parameter uses another configuration. Version is positive integer. Unchanged updates or redundant status transitions return422.

Responses expose document fields above excluding _id/history. Configuration defaults are materialized (nullable bounds and interval fields; measurement_type numeric); timestamps are ISO strings and effective_date is YYYY-MM-DD. History entries expose version, action(create/update/activate/deactivate), recorded_at, doctor and snapshot (the full configuration response at that version). Keys/hashes are hidden. No permanent deletion.

Errors:401 authentication/inactive account/session;403 role or patient scope;404 resource outside the authorized nested patient scope;409 duplicate identity, stale version, conflicting idempotency key or storage capacity;422 validation/no meaningful change. Idempotency is scoped to actor and configuration identity; identical retries return latest representation and append no duplicate history. Changed payload/action with same key409. Different identities are independent: use a new key for each intended create. On concurrency409 refresh and review, then use current version/new key for a deliberate update. No clinical contents appear in error messages.

## Synthetic integration examples
Create blood pressure requirement (doctor token, Idempotency-Key: synthetic-bp-create):
```json
{
  "parameter_id":"blood_pressure","context":"seated",
  "configuration":{
    "parameter_name":"Blood pressure","monitoring_reason":"Synthetic hypertension monitoring",
    "category":"periodic_measurement","source":"manual","structure":"multi",
    "components":[
      {"identifier":"systolic","name":"Systolic","unit":"mmHg"},
      {"identifier":"diastolic","name":"Diastolic","unit":"mmHg"}
    ],
    "frequency":{"kind":"weekly"},"effective_date":"2026-12-08",
    "clinical_instructions":"Synthetic instructions entered by the assigned doctor"
  }
}
```
Returns201 with configuration_id (64 hex), version1 and status active. No ranges are assigned by default.

Create fasting glucose independently:
```json
{"parameter_id":"glucose","context":"fasting","configuration":{"parameter_name":"Fasting glucose","monitoring_reason":"Synthetic diabetes monitoring","category":"periodic_measurement","source":"laboratory","structure":"single","components":[{"identifier":"value","name":"Glucose","unit":"mg/dL"}],"frequency":{"kind":"custom","interval":2,"interval_unit":"weeks"},"effective_date":"2026-12-08"}}
```
Use context post_meal or random for separate glucose requirements. A patient with blood pressure alone has no implicit glucose requirement. For thyroid use IDs tsh/t3/t4, source laboratory, doctor-selected unit and one value component each. HbA1c and weight use hba1c/weight similarly. Custom example ID custom_grip_strength, name Grip strength, component value/unit kg, and any doctor-selected valid frequency. These examples are integration data, not suggested clinical schedules.

Update: copy the complete returned configuration, change frequency to `{"kind":"monthly"}` or doctor-approved ranges/instructions, then PUT `/{configuration_id}` with `{"expected_version":1,"configuration":<complete reviewed object>}` and a new key. A syntactically valid synthetic range is `{"lower":10,"upper":20}`; this is not a medical recommendation. Returns version2. Deactivate via POST `/{configuration_id}/deactivate` with `{"expected_version":2}`; reactivate with version3. History retains snapshots1-4. GET `?status=inactive` lists inactive requirements; GET `/{id}/history?offset=0&limit=50` provides versions.

Frontend components: doctor-only parameter/context selector (reuse stable canonical IDs), custom parameter editor, component/unit/frequency controls, optional doctor-approved range editor, effective-date/instructions controls, activate/deactivate actions and version history. Cards show only selected patient's active requirements, category/source/frequency/effective date; do not imply that future effective dates or reminders are being scheduled. Patient/caregiver/family views are read-only. Preserve PR05 logout/patient-switch state isolation; clear protected state on401/403; handle409 via refresh/review. No measurement-entry UI/API, due dates or reminders until PR15. New UI has NOT been implemented or browser/end-to-end tested.

## Verification
Existing Python: `D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe`; cwd HealthCopilot_pr14/backend. No packages installed. Synthetic Mongo: verified container lifora-pr02-test-api has no mounts, tmpfs data, loopback27028. Random isolated databases cleaned by fixtures; no application database accessed.
```powershell
$env:PYTHONUTF8='1'
$env:MONGO_URI='mongodb://127.0.0.1:27028'
$env:MONGO_DB='lifora_pr14_unused'
$env:LIFORA_TEST_MONGO_URI=$env:MONGO_URI
$env:SEED_DEMO_DATA='false'
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
& 'D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe' -B -m pytest tests/test_monitoring_configurations.py tests/test_chronic_pain.py tests/test_symptom_episodes.py tests/test_permissions.py -q -p no:cacheprovider --tb=short
& 'D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe' -B -m pytest tests/test_monitoring_configurations.py -q -p no:cacheprovider --tb=short
```
Combined91 passed,0 failed/skipped,1 warning in88.88s. After broadening non-glucose contexts and adding a race test, affected suite18 passed,0 failed/skipped,1 warning in18.84s. Unchanged compatibility suites74 passed:92 distinct backend tests verified. Warning: existing Starlette/httpx TestClient deprecation. Coverage includes hypertension-only and combined conditions, thyroid/custom structures, frequencies/ranges, glucose and BP contexts, duplicate races, retries, updates/history, deactivation reserve, all roles/revocation/inactive account/nested scope, and PR05/PR12/PR13 compatibility.

From worktree root: `npm --prefix frontend run build` passed (292 modules,3.26s); `node --test frontend/tests/*.test.js` passed11,failed0,skipped0 (350.0716ms). Existing dependencies reused through local junction. These are automated unit/build checks, not frontend integration or browser/E2E acceptance. Existing model/report-worker/browser suites not rerun. `git diff --check` passed.

## Deployment, rollback and limitations
No required data migration or existing-record rewrite. New collection is created on first authorized insert; built-in unique _id provides correctness. Optional production performance index `(patient_id, status, configuration_id)` may be added only after separate approval/backup; no production index operation executed. All histories are retained on rollback: deploy prior code and leave the new collection intact. Future measurements must pin versions before they are implemented.

Limits: one lifetime configuration per canonical patient/parameter/context (reactivate instead of duplicate); custom semantic aliases require frontend governance; metadata-only effective dates; numeric structures only; no unit conversion or clinical plausibility engine; finite embedded history/linear scans. At capacity writes fail safely, and deactivation has reserved space. No autonomous diagnoses, scheduling, reminders or alert-threshold integration.

Changed files: backend/app/main.py, permissions.py; new monitoring_schemas.py, monitoring_configurations.py, backend/tests/test_monitoring_configurations.py; this handoff plus DEVELOPMENT_ROADMAP.md, PROJECT_PROGRESS.md, TESTING_GUIDELINES.md and GITHUB_ACHIEVEMENTS.md. Local AGENTS/master/workflow copies remain untracked/unstaged. Original checkout and FAISS snapshots untouched.

Manual integration checklist (not performed): doctor creates/updates a requirement; verify context duplicates rejected and range defaults empty; check read-only patient/caregiver/family cards; test patient-switch/session clearing and revoked access; review stale-version conflict and retry; deactivate/reactivate and inspect unchanged older snapshots; ensure new thresholds do not change emergency alerts. Next owner review, then friend's UI integration. PR03 on hold; PR06-PR11 with friend; PR15 not started. No commit, push, PR or merge.
