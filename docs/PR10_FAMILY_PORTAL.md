# PR10 Family Member portal - approved for replacement publication

Date: 2026-12-27. Worktree: `D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_pr10`; branch: `fix/pr10-family-portal`. Owner approved finalization and replacement publication after minimal review. Main was re-fetched and still matches the verified base; the 23-file manifest and whitespace checks pass. Existing verification is reused without reruns. PR10 remains unmerged; original PR #20 must remain untouched.

## Provenance and integration

- Original collaborator PR: [#20, feat(PR10): implement family portal dashboard (partial)](https://github.com/Sheerin-Rizwana-Y/HealthCopilot_current/pull/20).
- Source `feat/family-portal`, head `d86c9928936a5e0e2196bad604c677e066c3879a`, target `main`.
- Actual development base / merge-base: `887c75a05a107159f08c42678e4f340c566cdfac`.
- Fetched and verified main foundation: `bf20bfa0e001b1ed700bc021ae8506702b7adb62`, the independently confirmed merge of PR09-FIX #22 (2026-12-27T10:26:41Z). Original PR10 does not contain this fix.
- Original PR changed **six files**: this document, `frontend/src/App.jsx`, `MedicationsPanel.jsx`, `PatientOverview.jsx`, `family.js`, and `frontend/tests/family.test.js`.
- Original PR description reports 56 tests and a build passing, no browser testing. These are collaborator-reported results, not independently reproduced on the original head. GitHub returned no status checks; mergeability was UNKNOWN. Local merge simulation established conflicts in App.jsx and PatientOverview.jsx.
- Owner explicitly authorized resolving both conflicts. Latest main remained authoritative: preserve caregiver dashboard/structured symptom routing, manual physiological entry, emergency actions, duplicate exclusions, single AI panel, navigation guards and protected scope disposal. Family routes are integrated alongside these paths, never by replacing entire incoming files.
- Sarath's PR #20 contribution is retained as the family routing/shared PatientOverview and family-section-filter groundwork. The corrected `family.js` credits PR #20; both original helper-test intentions are retained (family section coverage corrected; Patient unchanged). Original branch/commit/PR remain untouched. No artificial coauthor identity or fabricated commit was added.
- The incoming blanket family medication readOnly restriction was deliberately not carried forward. Main already has the correct personal-medication gates and caregiver-only adherence controls. Only role-neutral explanatory wording changed in MedicationsPanel.

## Original findings and acceptance matrix

Locations below refer to the original PR head when specified. Final statuses describe frontend implementation plus mocked browser verification, not live backend acceptance.

| Requirement | Original status / defect | Final status and evidence |
| --- | --- | --- |
| Family role and linked selection | Partially implemented: App.jsx:445 mounts shared overview; other destinations retain legacy routes | Implemented through reuse: actual `family_member` role, existing linked selector; overview/symptoms/history/AI mount shared portal; two synthetic linked patients verified |
| Single overview, readings, trends, provenance, missing values | Implemented through reuse, runtime unverified | Implemented through reuse: one overview, actual source/quality/timestamps; unavailable values are not zero; accessible trends and 360/390/768/1440 layout verified |
| Profile/settings/logout and sidebar | Existing shared shell reused; runtime unverified | Implemented through reuse: all visible destinations exercised, profile opens, logout clears token; mobile drawer/Escape focus verified |
| Symptoms, seasonal episodes, observations, resolution/recurrence | Read components reused but sidebar legacy route incorrect | Implemented through reuse: structured sidebar, cold/cough/fever fixtures, resolved/recurrent episodes and previous episode link; no family symptom commands |
| Prolonged pain, actual scores, triggers/relief and functional impact | Read views reused; runtime unverified | Implemented through reuse: missing score and explicit zero remain distinct; history, walking/rest, mobility/sleep/activity visible; no interpolation or inferred recovery |
| Personalized configurations, schedules, measurements | Implemented through reuse, unverified | Implemented through reuse: backend schedule, versioned measurements, only configured parameters; patient B has no glucose monitoring; no entry/configuration mutation |
| Conditions, verification, clinical status and authorized notes | Incorrect: family.js:2-4 excludes records; PatientOverview.jsx:31 applies filter | Corrected: records included; shared read-only view, backend-filtered care_team notes; no condition/diagnosis/note controls |
| Personal medication create/update/close/history | Incorrect: PatientOverview.jsx:33 forces family readOnly; MedicationsPanel.jsx:35 disables permitted controls | Corrected: existing PR17 personal gates/forms reused; create/update/close exercised, expected version, conflict refresh, duplicate lock, identical lost-reply retry verified |
| Prescriptions, adherence, course/verification status | Read views reused, runtime unverified | Implemented through reuse: self-reported vs prescription/verification/status/applicability displayed, history/summary read-only, no caregiver adherence or PRN controls; Not recorded differs from Missed |
| Reports and evidence | Existing reports reused; structured evidence not enabled for family in main App | Corrected integration: ReportsPanel and ReportEvidence; authorized upload/retry/view/download, incomplete/recovered coverage, blob disposal on switch |
| Alerts, own inbox, preferences, emergency contacts | Reused views, unverified | Implemented through reuse: own read/acknowledge receipts/preferences, clinical open remains open after receipt; failed evaluation stays distinct; contacts read-only |
| Local AI and citations | Incorrect: family.js:2-4 excludes AI; dedicated destination unavailable | Corrected: one shared deterministic local AI panel, existing context/explanations/contracts/citations, partial evidence; no cloud/research activation |
| 401/403, bearer/no-store, scope disposal and stale responses | Existing safeguards reused, family-specific verification absent | Implemented through reuse: 401 session and 403 patient clearing; late symptom/AI responses rejected; forms/citations/report blobs disposed; no clinical localStorage |
| Persistent 409 review notice | Missing family integration in main App.jsx:435 | Corrected: family uses ClinicalNotice keyed by token/patient; refreshed version and explicit new action verified |
| Family tests and responsive evidence | Unverified: family.test.js:5-6 only two helpers, no browser evidence | Implemented: four focused Node tests plus 12 mocked browser groups and one focused detail/scope check; ten inspected screenshots |
| Actual backend authorization and persisted system acceptance | Unverified | Unverified at runtime; existing route/permission code inspected, backend unchanged. Remains PR20 |

## Actual API contracts and permission boundaries

All patient endpoints use `/api/v1/patients/{patient_id}` through the existing API client, bearer authentication and no-store handling. Server patient linkage remains authoritative (`require_patient_access` in medication/diagnosis scope functions); selecting or hiding UI cannot grant access.

- Read symptoms: GET `/symptom-episodes`, `/{episode}/observations`, `/pain-summaries/{episode}?days=30`. No family POST episode/observation/resolve/recurrence controls.
- Monitoring: GET `/monitoring-configurations`, configuration history, `/monitoring-schedules/{configuration}`, `/periodic-measurements`, `/periodic-measurements/trends`. Schedules and version applicability remain server-owned; no doctor configuration or caregiver measurement commands.
- Conditions and notes: GET `/medical-conditions` and history; `/clinical-notes` and history. `backend/app/diagnosis_review.py:243` note_query permits family care_team only, excluding patient-only and author-only notes. Detail/history use the same authorized query. Frontend renders server-authorized records; mocked note filtering is not a backend authorization test.
- Personal medications: POST `/medication-records/personal` with existing MedicationFields payload; POST `/{medication}/updates` with `{expected_version, reason, medication}`; POST `/{medication}/lifecycle` with `{expected_version, reason, status}` where supported closure is completed/discontinued. Server manager chooses personal_medications.write versus prescriptions.write; family has only the former. Start date/timezone are immutable on update; server rejects unsupported/backdated or closed-course edits. No backend contract changed.
- Medication reads: GET `/medication-records`, record history/summary/occurrences/adherence with supported date window/pagination; GET `/medication-eligibility`. Backend applicability distinguishes active/upcoming/completed courses. Shared UI gates personal controls by self_reported + active status; server remains authoritative for time applicability. No independent nonadherence algorithm or medicine-box administration inference.
- Commands use shared immutable serialized snapshots, Idempotency-Key, synchronous locks and expected versions. Uncertain outcomes retain identical key/payload; new logical actions use a new key. 409 refreshes and requires review. Pending drafts are memory-only and deliberately disposed on patient/session change; review authoritative history after abandoning an uncertain action.
- Reports: existing GET list/status/view/download and authorized POST upload/retry; family has reports.read/write in backend permissions. ReportEvidence uses GET `/report-index` and POST `/report-retrieval` with query/top_k. Protected blobs and request generations remain unchanged.
- Alerts: GET `/health-alerts`, detail/history/evaluations; POST receipt with recipient expected version and read/acknowledge action. GET `/api/v1/notifications?patient_id=...`, unread count; GET/POST own notification-preferences. Acknowledgement does not resolve clinical alerts or reveal another recipient's receipt state. Existing emergency respond/acknowledge permissions remain; family has no emergency resolve/contact-write grants.
- AI: POST `/ai/context` and `/ai/explanations`; shared question/topics/days payload, explanation mode local. This is deterministic assistance, not an offline LLM. Existing source citations and partial/recovered evidence states retained.

## Shared components preserved

PatientOverview, ClinicalRead/useClinicalRead/ReadState/Trend, SymptomsRead, MonitoringRead, ClinicalRecords/RecordHistory, MedicationsPanel, HealthAlertsPanel, ReportsPanel, ReportEvidence/AIAssistance, ClinicalNotice, CommandForm/useClinicalCommand, clinicalCommands, api protected scopes, AppShell/navigation, ProfilePage and AuthGate. No duplicate clinical implementation, second API client, redesign, dependency change or optional refactor.

Patient and caregiver source branches still use their existing routing/gates. PatientOverview's navigation guard and caregiver-specific Symptoms branch remain intact. CaregiverMeasurement/CaregiverAdherence/PRNAdministration continue to require caregiver role.

## Executed verification

| Command / evidence | Actual result |
| --- | --- |
| `node --test frontend/tests/*.test.js` | **74 passed, 0 failed/cancelled/skipped**, 602.3647 ms. One consolidated run. Baseline 70 preserved; four family tests added (two adapted collaborator helpers plus two permission/medication tests). Existing navigation expectation updated for family AI. |
| `npm run build --prefix frontend` | **Passed**, Vite 5.4.21, 317 modules, 7.53 s. JS 464.97 kB / gzip 137.42 kB; CSS 51.24 kB / gzip 11.28 kB. One production build. |
| Preview: `npm run preview -- --port 5191 --strictPort` from frontend | Loopback production bundle, used only for mocked verification. |
| Original project `.venv/Scripts/python.exe -B frontend/tests/family_browser.py`, URL `http://127.0.0.1:5191/` | **12/12 groups passed**. Existing PR08 Chrome/CDP helpers and fixtures reused; no new browser framework/dependency. Includes focused Patient identity/medication and Caregiver manual-reading/symptom/AI routing regression. |
| Same browser command with `LIFORA_FAMILY_DETAIL_ONLY=1` | **1 focused check passed**: medication draft disposal across patient switches, bearer/no-store and no clinical localStorage; four detail captures refreshed. |
| `git diff --check`; `git status`; complete manifest and staged-path check | Passed in isolated worktree; staged diff empty. Original checkout restricted artifacts not inspected. |

Node tests are helper/API-contract tests, browser tests mock all APIs, and note visibility is a server-contract fixture. No real backend authorization/persistence, database-free schema probe, indexing or actual server acceptance was run in PR10. Previous PR08 (20 browser groups, eight schema probes) and PR09-FIX (15 caregiver groups, eleven schema probes, focused emergency) evidence is reused for unaffected components, not counted as new PR10 execution.

Initial attempts are not counted as passes: Windows default decoding stopped the first edit before source writes; UTF-8 fixed it. Browser harness assertions initially omitted the selector placeholder, raced mobile viewport settling, and accessed the selector during expected scope unmount. Harness corrected using existing conventions; final full run passed. No production fixes or additional builds were required after browser testing. New mocked fixtures are test-only; production data is never fabricated.

## Screenshot evidence and visual review

Ten rendered synthetic/mocked screenshots in `docs/pr10-screenshots/`: overview at 360/390/768/1440, 390px drawer, 390px trends, 360px medication form, condition/authorized note detail, symptom recurrence/history, AI evidence/citations. All were opened and inspected, including refreshed detail images. Both pages of the owner's UI reference PDF were rendered and inspected. Responsive checks assert no horizontal overflow, main/card widths and header bounds. Cards/forms remain readable, inputs fit, navigation wraps, there is one overview/AI panel. This is representative visual verification, not full accessibility certification.

## Limitations, rollback and next developer handoff

- Complete at frontend and mocked-browser acceptance level, owner-approved for replacement publication. PR10 is NOT merged; merge is not authorized. Backend authorization, persisted idempotency/versions, real note privacy, report indexing/retrieval and end-to-end system acceptance remain pending PR20.
- No Docker, live patient/database access, migrations, external delivery, cloud AI, research inference, ESP32, FAISS investigation, dependency install or lockfile/environment/backend edit. Original checkout and earlier worktrees remain unchanged; restricted original FAISS status left untouched.
- No data/schema migration or rollback required. After any future approved publication/merge, rollback via a reviewed revert of the eventual PR10 correction commit(s), retaining PR09-FIX. Never reset owner work or restore older collaborator files wholesale.
- Owner-approved publication method: commit/push this correction branch and create a replacement PR to main referencing #20, original head, and Sarath's preserved contribution. Leave #20 untouched until the owner decides whether to close it as superseded. No force-push or history rewrite; no badge/coauthor claims. If owner prefers updating #20, coordinate a separately approved integration on its branch rather than force-pushing this base.
- Compact PR11 handoff only: reuse shared read domains, scope/command helpers and ReportEvidence; inspect actual doctor prescription/configuration/diagnosis contracts before adding controls. Preserve family personal-only writes, care_team note visibility and caregiver-only adherence/measurements. No PR11 work started.

## Complete changed-file manifest

**23 files** relative to verified main. Generated dist and dependency junction are ignored.

- `docs/DEVELOPMENT_ROADMAP.md`
- `docs/GITHUB_ACHIEVEMENTS.md`
- `docs/PR10_FAMILY_PORTAL.md`
- `docs/PROJECT_PROGRESS.md`
- `docs/TESTING_GUIDELINES.md`
- `docs/pr10-screenshots/ai-evidence-mocked.png`
- `docs/pr10-screenshots/conditions-notes-mocked.png`
- `docs/pr10-screenshots/drawer-390-mocked.png`
- `docs/pr10-screenshots/medication-form-360-mocked.png`
- `docs/pr10-screenshots/overview-1440-mocked.png`
- `docs/pr10-screenshots/overview-360-mocked.png`
- `docs/pr10-screenshots/overview-390-mocked.png`
- `docs/pr10-screenshots/overview-768-mocked.png`
- `docs/pr10-screenshots/symptom-history-mocked.png`
- `docs/pr10-screenshots/trends-390-mocked.png`
- `frontend/src/App.jsx`
- `frontend/src/MedicationsPanel.jsx`
- `frontend/src/PatientOverview.jsx`
- `frontend/src/family.js`
- `frontend/src/permissions.js`
- `frontend/tests/family.test.js`
- `frontend/tests/family_browser.py`
- `frontend/tests/navigation.test.js`
