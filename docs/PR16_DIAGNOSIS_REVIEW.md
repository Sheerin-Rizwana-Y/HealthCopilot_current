# PR16 - Diagnosis Review and Clinical History

## Implementation and preparation

Backend-only implementation on `feat/diagnosis-review` in `HealthCopilot_pr16`, based on freshly fetched `origin/main` `55fe2fb` (merge of PR15 / GitHub #8). PR15 is merged; eight roadmap features are now merged: 01, 02, 04, 05, 12, 13, 14, 15. PR16 finalization and publication are owner-authorized; merge is not authorized. The original implementation checkpoint was unstaged/uncommitted; see the finalization record below. Original `HealthCopilot_current` working files and pre-existing changes remain untouched. No new dependencies, application database access, live migration, UI edits, AI changes, prescriptions, notifications or emergency-rule changes.

Inspected existing profiles, `history`, symptoms/episodes, pain histories, monitoring configurations and periodic measurements. Existing `/history` and profile-linked `medical_history` remain backward compatible. Legacy writes explicitly remain `unverified`, including the old doctor diagnosis category. PR16 never upgrades legacy entries or caregiver observations into diagnoses. PR04 profiles supply ownership/associations; PR05 supplies active account/session, role and patient access checks. PR12/13 episodes and PR14/15 records can be referenced without modification.

## Database architecture and history

Two additive collections: `medical_conditions` and `clinical_notes`. Existing flat `history` cannot support versioned decisions or private note access without changing legacy contracts, so it is retained as a separate legacy source. There is no implicit copy or migration.

Each condition contains `condition_id`, `patient_id`, `name`, `description`, nullable `reported_onset_date`, `medical_history`, `source`, `reported_by`, `reporter_role`, `created_at`, `updated_at`, `updated_by`, `verification_status`, `clinical_status`, `original_report`, `last_review`, `references`, and integer `version` starting at 1. Actor identities come from authenticated server-side accounts. `created_at` is the reporting timestamp. `original_report` retains the original patient fields permanently; it is null for independent doctor diagnoses. `last_review` holds doctor/action/reason/time/version, or null before review. Names are unrestricted free text, including surgeries and uncommon conditions.

Each note contains `note_id`, `patient_id`, `category`, `text`, `visibility`, `source=doctor_clinical_note`, `reported_by` (author), `reporter_role=doctor`, creation/update metadata, references and version. Only the original author, while still assigned, can amend it. Other assigned doctors can author their own notes.

Both collections embed append-only `history` entries with `version`, `action`, `reason`, `actor`, `actor_role`, `recorded_at`, `references` and a complete post-action `snapshot`. The preceding event supplies previous values; version 1 preserves the original. Private command-key hashes and request fingerprints are excluded from all API responses. There are no history edit or record deletion APIs. This is API-enforced immutability, not protection against privileged direct database modifications; deployment database credentials must be restricted.

Each update uses one MongoDB compare-and-set on `_id`, `patient_id` and `version`, atomically updating current fields and appending history. No multi-document transaction or replica set is needed. Serialized BSON is checked against 15 MiB before writing, leaving headroom below MongoDB's 16 MiB limit. At capacity, updates fail with 409 and retain all history; there is no truncation. An approved future archival/continuation design is needed before such records can accept more changes. Notes may be authored separately; do not silently split condition histories or delete old events.

Creation uses a deterministic SHA-256 `_id` from patient, creation operation and authenticated actor/idempotency key. Built-in unique `_id` provides duplicate-request protection without new required indexes. Mutation fingerprints use validated/default-filled JSON. Duplicate commands return the current record without adding events (201 for creation, 200 for updates), even if subsequent commands advanced its version. Changed content with the same key within its scope returns 409. Create-key scope is patient + actor + creation endpoint; update-key scope is record + actor across actions. New keys are new requests; semantic duplicate disease detection is intentionally not claimed. Clients must reuse the same key and body after timeout. Timestamps use UTC millisecond precision to match MongoDB and keep retries consistent.

## Verification and clinical transitions

| Action | Actor | Allowed previous verification | Result |
|---|---|---|---|
| Self-report | Owning patient | New | pending_review; clinical unknown |
| Independent diagnosis | Assigned doctor | New | confirmed; chosen clinical status |
| confirm | Assigned doctor | pending_review, needs_clarification | confirmed |
| reject | Assigned doctor | pending_review, needs_clarification, confirmed | rejected; clinical unknown |
| correct | Assigned doctor | Any of the four states | confirmed; clinical unknown |
| request_clarification | Assigned doctor | pending_review, rejected; patient-source only | needs_clarification |
| Clarification response | Owning patient | needs_clarification; patient-source only | pending_review |
| Clinical status change | Assigned doctor | confirmed only | Verification remains confirmed |

Rejection, correction and clarification requests require a nonblank reason. Correction requires changed complete condition fields and preserves the original report plus all prior decisions; omitted optional corrected fields become their defaults, so editors must send all fields they intend to retain. Rejected reports cannot be directly confirmed: a doctor must correct the information, or request clarification and reassess. A previously confirmed diagnosis may be explicitly retracted with a rejection reason; that is **not disease resolution**. A rejected entry has clinical status unknown, and must never be displayed as resolved. Repeated/no-op confirmation and unchanged clinical status are rejected.

Clinical statuses: `active`, `resolved`, `in_remission`, `unknown`. Any different status is allowed on a confirmed condition with a doctor reason, allowing relapse and reassessment without inventing clinical rules. Correction resets status to unknown for an explicit later clinical decision. Confirmation alone never creates monitoring, medication, threshold or emergency records.

## Permissions and note visibility

| Role | Conditions/history | Self-report/clarification response | Diagnosis/review/status | Notes |
|---|---|---|---|---|
| Patient | Own records, including unverified/rejected and doctor feedback | Own only | Denied | Explicitly shared only |
| Caregiver | Currently assigned patient | Denied | Denied | care_team only |
| Family member | Currently linked patient | Denied | Denied | care_team only |
| Doctor | Currently assigned patient | Denied | Allowed | Create; own amendments; permitted reads |
| Admin | Denied | Denied | Denied | Denied |
| Technician | Denied | Denied | Denied | Denied |

Every request, including an idempotent replay, checks active account/session, centralized capability, current association and (for patients) ownership. Private notes return 404 to otherwise authorized users; unauthorized patient scope returns 403. Note lists filter before pagination, and note history follows the same visibility.

* `author_only` (default): only its author, while actively assigned.
* `patient`: owning patient and all currently assigned doctors; excludes caregiver/family.
* `care_team`: owning patient and currently linked caregiver/family/doctors.

Visibility is immutable. An amendment cannot expose historical private text. To share selected information, the doctor creates a separate explicit shared note. Already shared text cannot be retracted from users who have seen it. Review reasons/clarification exchanges are medical-history feedback visible to all authorized care roles; private observations belong in `author_only` notes, not review reasons.

## API contracts

All paths below are relative to `/api/v1/patients/{patient_id}`. All require `Authorization: Bearer <token>`. Every POST also requires `Idempotency-Key` of 8-128 ASCII letters/digits/underscore/hyphen. JSON requests reject unknown fields; clients cannot supply actor, verification, timestamps or record versions other than `expected_version`.

| Method/path | Request | Success |
|---|---|---|
| POST `/medical-conditions` | Condition fields | 201 condition |
| GET `/medical-conditions` | Optional verification_status, clinical_status, offset, limit | 200 array of conditions |
| GET `/medical-conditions/{id}` | None | 200 condition |
| GET `/medical-conditions/{id}/history` | offset, limit | 200 chronological event array |
| POST `/diagnoses` | Condition fields + reason + optional clinical_status/references | 201 confirmed condition |
| POST `/medical-conditions/{id}/review` | expected_version, action, optional reason/correction/references | 200 condition |
| POST `/medical-conditions/{id}/clinical-status` | expected_version, clinical_status, reason | 200 condition |
| POST `/medical-conditions/{id}/clarifications` | expected_version, response | 200 condition |
| POST `/clinical-notes` | category, text, optional visibility/references | 201 note |
| GET `/clinical-notes` | offset, limit | 200 visible note array |
| GET `/clinical-notes/{id}` | None | 200 visible note |
| GET `/clinical-notes/{id}/history` | offset, limit | 200 visible event array |
| POST `/clinical-notes/{id}/amendments` | Full note fields + expected_version + reason | 200 note |

Pagination: offset defaults 0 (0-100000); limit defaults 50 (1-200). Lists sort by stable condition/note ID; history sorts by ascending version. Arrays contain no total count; request the next offset while a full page is returned. Empty is `[]`. Verification filters accept exactly the four documented states; clinical filters exactly the four clinical states. Pending doctor queue is patient-scoped `GET /medical-conditions?verification_status=pending_review`; also inspect `needs_clarification` separately. No global patient-unscoped queue.

Condition fields: required nonblank `name` <=200 chars; `description` and `medical_history` default empty, <=4000 each; `reported_onset_date` defaults null or ISO YYYY-MM-DD, from 1900 through current UTC date. Expected versions must be strict positive integers (booleans rejected). Reasons/responses <=4000; independent diagnoses, status changes and note amendments require nonblank reasons. Confirmation reason defaults empty. Clinical status defaults unknown on doctor creation.

Note `category` is one of `observation`, `diagnosis_review`, `follow_up`, `treatment_recommendation`; text nonblank <=8000. These notes do not prescribe medications, schedule treatment or alter emergency decisions.

`references` defaults `[]`, maximum 20. Each is `{kind, record_id, version?}`. Supported kinds and IDs:

| Kind | Existing ID | Version |
|---|---|---|
| symptom_episode | episode_id (PR12/13) | Supplied existing version or current pinned at submission |
| monitoring_configuration | configuration_id (PR14) | Supplied existing version or current pinned at submission |
| measurement | measurement_id (PR15) | Omit; immutable measurement already pins config |
| report | report_id (PR02) | Omit |
| legacy_history | Existing history `id` (Mongo ObjectId string) | Omit |
| condition | condition_id (PR16) | Supplied existing version or current pinned at submission |

All references must resolve under the same patient. Foreign/missing references return generic 422 without disclosing another patient's existence. Versions on unversioned types are rejected. References do not copy report contents or infer diagnoses. Current record references describe the latest action; earlier references remain in their immutable events. Clinical notes can reference conditions, but conditions cannot reference private notes, avoiding a private-note disclosure path.

## Synthetic JSON examples

IDs below are illustrative; use IDs returned by the actual API. No production data is included.

Patient POST `/medical-conditions`:

```json
{"name":"Hypertension","description":"Patient-reported prior condition","reported_onset_date":"2020-06-01","medical_history":"Synthetic history supplied by patient"}
```

Complete response shape (server ID shortened for readability):

```json
{"condition_id":"synthetic-condition-id","patient_id":"SYN-A","name":"Hypertension","description":"Patient-reported prior condition","reported_onset_date":"2020-06-01","medical_history":"Synthetic history supplied by patient","source":"patient_self_report","verification_status":"pending_review","clinical_status":"unknown","original_report":{"name":"Hypertension","description":"Patient-reported prior condition","reported_onset_date":"2020-06-01","medical_history":"Synthetic history supplied by patient"},"last_review":null,"references":[],"reported_by":"patient@example.invalid","reporter_role":"patient","created_at":"2026-12-10T10:00:00+00:00","updated_at":"2026-12-10T10:00:00+00:00","updated_by":"patient@example.invalid","version":1}
```

Doctor review POST `/medical-conditions/{id}/review` alternatives (each starts from its own valid version):

```json
{"expected_version":1,"action":"confirm","reason":"Reviewed synthetic clinical evidence","references":[]}
```

```json
{"expected_version":1,"action":"reject","reason":"Reported condition is inaccurate"}
```

```json
{"expected_version":1,"action":"correct","reason":"Corrected condition description after review","correction":{"name":"Synthetic corrected condition","description":"Reviewed description","reported_onset_date":"2020-06-01","medical_history":"Preserved relevant history"}}
```

```json
{"expected_version":1,"action":"request_clarification","reason":"Please clarify when the condition was first reported"}
```

Patient POST `/medical-conditions/{id}/clarifications` after that request:

```json
{"expected_version":2,"response":"The condition was first reported in June 2020"}
```

Doctor POST `/diagnoses`:

```json
{"name":"Synthetic thyroid disorder","description":"Doctor-entered assessment","reported_onset_date":null,"medical_history":"Reviewed synthetic history","clinical_status":"active","reason":"Recorded after clinical review","references":[{"kind":"measurement","record_id":"returned-measurement-id"},{"kind":"symptom_episode","record_id":"returned-episode-id","version":2}]}
```

Diagnosis response uses the condition shape, `source=doctor_diagnosis`, `verification_status=confirmed`, `original_report=null`, `reporter_role=doctor`, and `last_review={doctor,action:doctor_diagnosis,reason,recorded_at,version:1}`. Review mutations retain the creation identity/time/source and increment version/update metadata; `last_review` reflects the latest review, not a later clinical-status change.

Doctor POST `/medical-conditions/{id}/clinical-status`:

```json
{"expected_version":2,"clinical_status":"in_remission","reason":"Doctor-documented status reassessment"}
```

Doctor POST `/clinical-notes`:

```json
{"category":"follow_up","text":"Synthetic follow-up instructions for the patient","visibility":"patient","references":[{"kind":"condition","record_id":"returned-condition-id","version":2}]}
```

Note response shape:

```json
{"note_id":"synthetic-note-id","patient_id":"SYN-A","category":"follow_up","text":"Synthetic follow-up instructions for the patient","visibility":"patient","source":"doctor_clinical_note","references":[{"kind":"condition","record_id":"returned-condition-id","version":2}],"reported_by":"doctor@example.invalid","reporter_role":"doctor","created_at":"2026-12-10T10:00:00+00:00","updated_at":"2026-12-10T10:00:00+00:00","updated_by":"doctor@example.invalid","version":1}
```

Doctor POST `/clinical-notes/{id}/amendments` (same visibility required):

```json
{"expected_version":1,"category":"follow_up","text":"Amended synthetic follow-up instructions","visibility":"patient","references":[],"reason":"Clarified wording"}
```

History response is an array. Each element has this shape; `snapshot` is the full condition/note response shape above, not a delta:

```json
{"version":2,"action":"confirm","reason":"Reviewed synthetic evidence","actor":"doctor@example.invalid","actor_role":"doctor","recorded_at":"2026-12-10T10:05:00+00:00","references":[],"snapshot":{"condition_id":"synthetic-condition-id","patient_id":"SYN-A","name":"Hypertension","description":"Patient-reported prior condition","reported_onset_date":"2020-06-01","medical_history":"Synthetic history supplied by patient","source":"patient_self_report","verification_status":"confirmed","clinical_status":"unknown","original_report":{"name":"Hypertension","description":"Patient-reported prior condition","reported_onset_date":"2020-06-01","medical_history":"Synthetic history supplied by patient"},"last_review":{"doctor":"doctor@example.invalid","action":"confirm","reason":"Reviewed synthetic evidence","recorded_at":"2026-12-10T10:05:00+00:00","version":2},"references":[],"reported_by":"patient@example.invalid","reporter_role":"patient","created_at":"2026-12-10T10:00:00+00:00","updated_at":"2026-12-10T10:05:00+00:00","updated_by":"doctor@example.invalid","version":2}}
```

Event actions: `self_report`, `doctor_diagnosis`, `confirm`, `reject`, `correct`, `request_clarification`, `clarification_response`, `clinical_status`, `clinical_note`, `note_amendment`. For clarification responses, event `reason` holds the patient's response text. Clinical note text resides in the event snapshot. List/detail responses omit embedded history; retrieve history separately.

## Frontend handoff (integration pending PR06-PR11)

Patient: free-text condition form, nullable onset, history text; label new entries "Self-reported - pending review". Show verification independently from clinical state and preserve the original report in the history view. Display doctor clarification requests and send versioned responses. Patients have no confirm/reject/status actions.

Caregiver/family: combine permitted PR16 history with the existing legacy `/history` view, keeping legacy/unverified, caregiver observations and doctor-confirmed diagnoses visibly distinct. Never promote a legacy `category=diagnosis` label to verified. Do not replace or hide existing history when PR16 list is empty. Caregiver symptom reporting continues through PR12/13. Neither role gets diagnosis mutations. Only request and display API-permitted notes.

Doctor: select an authorized patient using existing profile/patient APIs; display pending-review and needs-clarification queues, details, original report and chronological decisions. Offer allowed actions from the transition table, reasons and correction fields, separate confirmed-condition clinical status controls, and note visibility choices. Default note visibility must remain author_only. Load real symptoms, monitoring versions, measurements and reports for reference selection; no fabricated recommendations or diagnosis inference.

Loading: disable duplicate action buttons while the request is in flight; use a fresh idempotency key per deliberate action and retain it across retries. Empty: show an explicit empty state, retaining separate legacy history. Render supplied text as text, not raw HTML. Clear all patient-scoped state and drafts on logout/patient switch; cancel or discard stale responses.

Errors: 401 requires reauthentication; 403 means revoked/unauthorized access, clear scoped state; 404 hides missing/private records. 422 displays validation details without echoing secrets. 409 displays the server message: version conflict requires refresh and a deliberate new action/key; idempotency-content conflict requires restoring the original retry body; invalid transitions require refreshing allowed actions; storage capacity requires support and must never be bypassed by dropping history. Retry network/5xx uncertainty with the original key/body, not a new key. All API responses retain existing `Cache-Control: no-store`.

Error response examples:

```json
{"detail":"Record changed; refresh before updating"}
```

```json
{"detail":[{"loc":["body","expected_version"],"msg":"Input should be a valid integer","type":"int_type"}]}
```

## Future PR19 source contract

Use source plus verification together: `patient_self_report` may later be confirmed by a doctor, but its origin remains patient-authored; `doctor_diagnosis` is initially confirmed but may be rejected later. Only current confirmed records are confirmed diagnoses. Pending, rejected and clarification records are not established diagnoses. PR12/13 caregiver observations remain observations. `doctor_clinical_note` has its own access policy and cannot be indiscriminately supplied to AI. Preserve referenced versions and the decision history. No RAG/FAISS/Groq/CNN/Random Forest integration is implemented or modified here.

## Indexes, migration and rollback

No data/schema migration is required. Built-in `_id` uniqueness is required and automatic. Recommended optional performance indexes are defined in `backend/app/migrate_diagnoses.py`:

* medical_conditions: `(patient_id, verification_status, condition_id)` and `(patient_id, clinical_status, condition_id)`.
* clinical_notes: `(patient_id, visibility, note_id)` and `(patient_id, reported_by, note_id)`.

From backend, existing project `.venv` Python `-B -m app.migrate_diagnoses` prints index names without importing or accessing the database. Only after separate deployment approval and an approved backup, run `-B -m app.migrate_diagnoses --apply` against explicitly approved configuration. It only adds indexes; it never rewrites legacy history. Tests apply it solely to random disposable synthetic databases. No application migration/backup was performed during PR16.

Rollback: deploy previous application code; retain both collections and histories. Old application versions cannot display PR16 records, so coordinate rollback visibility with the care workflow. Do not delete collections, drop history or convert confirmation to legacy labels. Retain indexes unless separately approved otherwise. No environment variable changes or dependency changes are required.

## Changed files

* backend/app/main.py - router registration.
* backend/app/permissions.py - centralized patient-report and doctor-review capabilities.
* backend/app/diagnosis_schemas.py - strict mutation/reference validation.
* backend/app/diagnosis_review.py - condition/diagnosis/history/note APIs.
* backend/app/migrate_diagnoses.py - optional additive indexes.
* backend/tests/test_diagnosis_review.py - isolated synthetic integration tests.
* docs/PR16_DIAGNOSIS_REVIEW.md, PROJECT_PROGRESS.md, DEVELOPMENT_ROADMAP.md, TESTING_GUIDELINES.md, GITHUB_ACHIEVEMENTS.md - contracts, evidence and status.

## Actual verification

**Final combined run: 157 passed (22 PR16 + 135 affected regressions), 0 failed/skipped, 119.90 seconds.** One existing Starlette/httpx deprecation warning; no dependency change made. Initial targeted run: 17 passed, 3 failed; the failures exposed MongoDB millisecond truncation versus microsecond creation responses. Fixed PR16 timestamps to millisecond precision. A secondary-doctor synthetic token call was also corrected during review before the final run. No failures are counted as passes.

Frontend (run once from PR16 root): `node --test frontend/tests/*.test.js`: 11 passed, 0 failed, 0 skipped, 210.8163 ms. `npm --prefix frontend run build`: passed, 292 modules, 3.28 seconds. Existing node_modules reused by junction; no installation. No new UI/browser/E2E acceptance claim.

Backend command from `HealthCopilot_pr16/backend`:

```powershell
$env:MONGO_URI='mongodb://127.0.0.1:27028'
$env:MONGO_DB='lifora_pr16_unused'
$env:LIFORA_TEST_MONGO_URI='mongodb://127.0.0.1:27028'
$env:SEED_DEMO_DATA='false'
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
& 'D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe' -B -m pytest tests/test_diagnosis_review.py tests/test_profiles.py tests/test_permissions.py tests/test_symptom_episodes.py tests/test_chronic_pain.py tests/test_monitoring_configurations.py tests/test_periodic_measurements.py -q -p no:cacheprovider --tb=short
```

Existing fixture creates/drops random `lifora_pr04_test_*` databases with synthetic records and real authentication; no application startup/lifespan or seeding is invoked. Verified container `lifora-pr02-test-api` binds only loopback 27028, uses tmpfs data/config and has no mounts. Shared fixture naming is retained for compatibility. No AI, hardware or report-worker suites were run.

Final review: removed two unused non-route permission-map entries; reran `tests/test_permissions.py::test_route_coverage_and_default_deny` using the same environment: **1 passed**, one existing warning, 2.77s. This repeats one of the 157 tests, not an additional distinct test. Database-free `-B -m app.migrate_diagnoses` printed the four expected index names successfully. `git diff --check` passed; the staging area is empty. The synthetic test container was returned to stopped state after verification.

## Limitations and manual acceptance checklist

Embedded histories have a finite 15 MiB budget; no archival tooling. Idempotency does not detect semantic duplicates submitted with new keys. No deletion, global review queue, bulk legacy migration, private-to-shared note conversion, prescription creation, UI integration or production deployment. Existing legacy endpoints remain available and unverified, so clients must adopt PR16 for the new workflow. Current associations govern access; revocation cannot undo disclosures already seen. Application authorization and writes are not a cross-collection transaction with simultaneous account administration, matching the existing PR05 request-time authorization model.

Manual UI acceptance pending frontend integration:

- [ ] Patient enters an arbitrary condition/surgery and sees pending review, never automatic confirmation.
- [ ] Doctor requests clarification; patient responds; doctor confirms or rejects with preserved history.
- [ ] Doctor corrects a condition; original report and all prior decisions remain visible.
- [ ] Confirmed clinical status changes independently; rejection is not shown as resolution.
- [ ] Doctor authors private and explicitly shared notes; each role sees only permitted notes/history.
- [ ] Amendments retain author/time/history and cannot change visibility.
- [ ] Foreign references and stale versions are rejected without leaking other records.
- [ ] Retried submission creates no duplicate; competing updates produce one winner and one conflict.
- [ ] Revoked users lose access; patient switching/logout clears notes/history and stale responses.
- [ ] Existing legacy medical history remains visible as legacy/unverified; symptoms stay observations.
- [ ] No monitoring, medication or emergency action is triggered by diagnosis confirmation.

Next action: review the owner-authorized PR and checks; merge requires separate explicit approval. PR03 remains on hold; do not start PR17 without explicit approval.

## PR16 finalization - 2026-12-10

Owner authorized staging, commit, push and PR creation. Freshly fetched origin/main remains `55fe2fb65f09d24f217289fe06488708d40236d1`, matching the feature base. Focused review found no blocking ownership/assignment, verification/status-transition, original/history preservation, private-note visibility/history/amendment, cross-patient reference, atomic-version/idempotency, BSON-capacity or legacy-compatibility issue. No implementation changes or test reruns: reused 157 backend passes, 11 frontend passes and successful production build, plus the previously recorded final route/default-deny recheck. One existing dependency warning remains.

Only the eleven intended PR16 source/test/documentation files are authorized for publication. No sensitive artifacts, secrets, patient data, unrelated reference files, dependency changes or original-checkout edits. No required schema/data migration; optional additive performance indexes require separate deployment approval. Finite 15 MiB history capacity has no archival workflow. Review reasons are shared medical-history feedback, not private notes; legacy endpoints do not read clinical_notes. Future PR19 must enforce each note's visibility and current patient association for retrieval, derived context and output, rather than broadly indexing private notes. Frontend integration remains pending PR06-PR11. Next: PR review/checks; merge requires separate explicit approval. PR03 remains on hold; PR17 not started. Merged roadmap count remains 8/20; no badge award claimed.

---
