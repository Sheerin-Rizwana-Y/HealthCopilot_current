# PR08 - Patient portal and shared clinical UI

Status: implemented; owner authorized publication, awaiting PR review and merge. Updated 2026-12-26. The earlier partial checkpoint is superseded by this continuation.

## Base and scope

Worktree: `D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_pr08`; branch: `feat/patient-portal`.
Verified base: `b793b07c17bc3c180eb34e071fd1e98173467376`, fetched origin/main when the worktree was created. GitHub PR07 #15 was verified MERGED at 2026-12-23T17:31:19Z, incorporating `f3eea18b040961baf171c09abfa3f93d5b6a05f6`. PR01-PR07 and PR12-PR19 are merged: **15/20 (75%)**. PR08 does not count until merge.

Objective: an authorized own-patient overview and reusable clinical read/mutation components, using existing backend services. No other role portal, hardware integration, backend modification, cloud transmission, research inference or PR20 work is included.

## Completed patient workflows

- Own identity, optional profile completion and profile access; no arbitrary patient selector or manual sensor controls.
- Recorded physiological values, fall status, source/quality and timestamps; up to 30 actual historical records, chronological scatter plots and accessible exact-value tables. Null values remain unavailable. Single-point charts remain visible; recorded minima/maxima never use artificial axis padding. No live hardware-connectivity claim.
- Recent symptoms, configured monitoring, medication records and health alerts summarized from actual APIs, with detailed paginated views. Empty and unavailable states are separate.
- Read-only active/resolved symptom episodes, observation history, prolonged/recurring pain summaries, impacts, recurrence reference and actual reported scores. Carried-forward scores are not counted as new reports. Prolonged pain does not require daily reporting.
- Active/inactive/all configured monitoring, component names/units/ranges/frequency, historical measurements, backend due/overdue/completed periods, next schedule, and per-version/component trends. Trend date filtering supports narrowing large datasets. Continuous sensor configurations do not call periodic schedule APIs. Glucose context and BP components remain distinct.
- Condition self-reporting and requested clarification responses with exact versions; pending, clarification, rejected, corrected and confirmed labels. Authorized clinical notes and amendment history remain read-only. Legacy history is explicitly unverified.
- Personal medication creation, updates and closure; prescription viewing, structured schedules, version history, actual occurrences/adherence and authoritative summary/eligibility. Patients cannot edit prescriptions or report caregiver adherence. Not recorded is never Missed; no frontend non-adherence rule or medicine-box administration claim.
- Unified health alerts and recipient-specific notification inbox/count, read/acknowledgement actions and in-app preferences. Acknowledgement does not resolve an alert. Existing emergency controls remain. Email preference is preserved; the UI does not activate external delivery.
- Existing report upload/status/retry/view/download remain in unchanged `ReportsPanel.jsx`. Separate index/retrieval availability distinguishes absent documents, no relevant evidence, unavailable index, retrieval failure, recovered generation and incomplete coverage. Failed indexing does not hide report viewing.
- PR19 authorized context and local deterministic explanations, request-local citations, source facts, timestamps, provenance, verification, partial evidence and provider-unavailable handling. Context/citations are discarded on 409; a fresh request is available. Cloud/provider mode is not selectable; no offline-LLM or diagnosis claim.

## Endpoint integration matrix

All patient paths below are under `/api/v1/patients/{authorized_patient_id}`; patient identity comes from the existing authorized session/list, never an editable patient ID. Bearer/no-store/status handling uses the existing `api.js`.

| Domain | Actual endpoints | Contract and permission |
| --- | --- | --- |
| Physiology | GET `/dashboard`, `/vitals?limit=30` | Existing bootstrap; nullable actual readings only |
| Episodes | GET `/symptom-episodes?status&offset&limit`, `/{episode_id}/observations?offset&limit` | Patient read-only; caregiver writes remain outside this portal |
| Pain | GET `/pain-summaries/{episode_id}?days=30` | Only recurring/prolonged pain; explicit observations, no interpolation |
| Monitoring | GET `/monitoring-configurations?status&offset&limit` | Doctor configurations read-only |
| Measurements | GET `/periodic-measurements?configuration_id&offset&limit`, `/periodic-measurements/trends?configuration_id&start&end`, `/monitoring-schedules/{configuration_id}?lookback_periods=30` | Backend schedule states; chart groups preserve versions/units |
| Conditions | GET/POST `/medical-conditions`; GET `/{id}/history`; POST `/{id}/clarifications` | `name, description, reported_onset_date, medical_history`; clarification `expected_version, response`; patient only |
| Notes | GET `/clinical-notes`, `/{id}/history` | Backend filters patient/care-team visibility; no private-note or doctor-write endpoint requested |
| Medications | GET `/medication-records`; POST `/medication-records/personal`; POST `/{id}/updates`, `/{id}/lifecycle`; GET `/{id}/history`, `/occurrences`, `/adherence`, `/summary`; GET `/medication-eligibility` | Strict structured fields, expected versions and reasons; backend eligibility; date filters/pagination |
| Alerts | GET `/health-alerts`, `/{id}`, `/{id}/history`, `/health-alert-evaluations`; POST `/{id}/receipt` | Recipient version + `read`/`acknowledge`; clinical lifecycle separate |
| Notifications | GET `/api/v1/notifications?patient_id&filters&offset&limit`, `/notifications/unread-count?patient_id`; GET/POST `/notification-preferences` | Self-recipient state only; preserve existing email preference |
| Reports | Existing `/reports` operations plus GET `/report-index`, POST `/report-retrieval` | Retrieval body `query, top_k`; no filesystem path rendering or index writes |
| AI | POST `/ai/context`, `/ai/explanations` | `question, topics, days`; explanations additionally `mode: local` only |

## Shared safeguards and reuse for PR09-PR11

- `ClinicalRead.jsx`: cancellable `useClinicalRead`, explicit resource states, pagination, accessible trends/readings. Path/token/revision matching prevents a previous response from rendering even before effect cleanup.
- `clinicalRead.js`: finite recorded-value handling, chronological points, actual range, score provenance, supported pain-summary selection and encoded patient paths.
- `ClinicalCommands.jsx` and `clinicalCommands.js`: immutable request snapshot plus Idempotency-Key; a synchronous submission lock; uncertain outcomes lock editing and offer an identical retry. New actions receive new keys. 409 refreshes authoritative records and shows a persistent conflict notice instead of overwriting newer versions.
- `SymptomsRead`, `MonitoringRead`, `ClinicalRecords`, `MedicationsPanel`, `HealthAlertsPanel`, `ClinicalEvidence`: independently reusable domains, no duplicate API client or clinical database. New role workflows must use centralized permissions and their actual backend contracts; do not simply enable patient forms for another role.
- Reuse the PR07 session/patient generation boundary. Mount domain components keyed to the protected patient/session when reused. Dispose on scope change; do not persist clinical records, drafts, citations or pending commands in localStorage.
- `useEvidenceRequest` clears previous evidence before requests, cancels superseded/unmounted work and rejects late results. Existing PR07 API handling remains authoritative for session 401 and patient 403. Navigation hiding is not authorization; backend RBAC/patient isolation is still required.
- Existing AuthGate, profile validators/password reauthentication, ReportsPanel/blob cleanup, API client and shared drawer logic were not rewritten. Other roles retain their existing pages.

## Mobile defect and correction

The desktop `.pr07-shell.app-shell` selector has two class selectors, while the mobile `.pr07-shell` override had only one. In collapsed mode, the desktop grid therefore won at mobile widths; the fixed drawer left the main content squeezed into the 76px grid column. Expanded mode had a stronger mobile rule, so a simple overflow assertion missed the collapsed case.

Minimum correction: use `.pr07-shell.app-shell` for the mobile display override too. Desktop grid widths and drawer behavior are unchanged. Clinical cards/forms use `minmax(0,1fr)`, bounded inputs, wrapping navigation and stacked mobile cards. Charts scale within their cards; touch controls have at least 44px targets.

Browser assertions now check main-content width, visible card widths, form input widths and header bounds, in addition to horizontal overflow. Actual screenshots were visually inspected at 360, 390, 768 and 1440px, plus scrolled mobile charts, medication form and the modal drawer. The earlier compressed mobile screenshot is replaced by corrected evidence. Final detail captures were scrolled to show history, notes, medication summaries and actual citations; all displayed identities and data are synthetic.

## Friend contribution attribution and audit delta

Selectively adapted the audited friend's `RoleOverview.jsx` reading-card, latest-record timestamp, actual-data trend and responsive-card presentation patterns from the preserved frontend ZIP extraction. The original friend contribution remains credited as presentation groundwork. New contract integration, null/provenance handling, accessible single-point/actual-range correction, clinical domain forms and scope-aware hooks are this PR08 work. No older App/API client, mock clinical workflow, dependency manifest or Vite 8 configuration was copied.

Existing audit evidence was reused, not repeated. PR08 acceptance rows 08-01 through 08-07 now have frontend implementation evidence here: own patient scope (A04/A06), truthful trends (A21), report preservation (A09), PR12-15 read panels (A10/A11), conditions/notes (A12), structured medications (A13), alerts/AI (A14/A15). These are frontend/mocked results, not real backend system acceptance. Original audit documents/worktree remain untouched.

## Verification

- Focused Node tests: 15/15 read/payload/permission/retry tests passed during development.
- Final consolidated command: `node --test frontend/tests/*.test.js`: **54 passed, 0 failed/cancelled/skipped**, including all 39 pre-existing tests; 381.3764 ms.
- Final production command: `npm run build --prefix frontend`: **Vite 5.4.21 passed**, 311 modules, 3.51 s. Final JS 447.89 kB (133.00 kB gzip), CSS 51.24 kB (11.28 kB gzip). One additional build followed the final visual review corrections (a monitoring separator encoding artifact and clearing prior-action notices on navigation). The preceding build passed in 8.52 s; the 3.51 s build is the final artifact. The 15 affected Node tests passed again; the 54-test consolidated result was reused for unchanged logic.
- Focused development browser: 20/20 groups passed before final production rerun. Final production browser verification: **20/20 groups passed** against the final production bundle; **8/8 database-free schema probes passed** (six actual submitted command bodies and two read-fixture/schema checks).
- Browser command: set `LIFORA_TEST_FRONTEND_URL=http://127.0.0.1:5182/`, then run original project `.venv/Scripts/python.exe -B frontend/tests/patient_browser.py`. Chrome uses a temporary isolated profile, blocked external DNS and synthetic fetch fixtures; no application database or backend authentication acceptance.
- Database-free probes validate actual submitted condition/clarification/medication bodies using existing backend Pydantic schemas. Read fixtures are also checked against symptom/monitoring schema classes. No route/database modules or real records are imported.
- No backend regression suite, Docker, installs, migrations, external notifications, cloud AI or research inference ran.
- Existing PR06 browser evidence is reused where unchanged; final consolidated tests rerun its contracts/validators. PR07 cancellation/report tests are part of the consolidated suite, with patient report interactions also checked in the PR08 browser run.

## Screenshots

All images in `docs/pr08-screenshots/` are actual rendered **mocked API** browser captures, using synthetic identities and clinical fixtures. They are not proof of backend authorization, clinical state or successful persisted submissions.

- `layout-360-mocked.png`, `layout-390-mocked.png`, `layout-768-mocked.png`, `layout-1440-mocked.png`: required width evidence.
- `01-patient-desktop-mocked.png`, `02-patient-mobile-mocked.png`: own-patient overview.
- `03-symptoms-pain-mocked.png`, `04-monitoring-mocked.png`, `05-thyroid-versions-mocked.png`, `06-empty-monitoring-mocked.png`: episodes/pain, configured measurements, version/unit separation and empty state.
- `07-conditions-notes-mocked.png`, `08-medications-mocked.png`, `09-alerts-notifications-mocked.png`, `10-ai-citations-mocked.png`, `11-reports-mocked.png`: remaining domains.
- `mobile-drawer-390-mocked.png`, `mobile-trends-390-mocked.png`, `mobile-medication-form-360-mocked.png`: drawer, chart and form visual verification.

Scenario coverage: combined hypertension/diabetes monitoring with prolonged knee pain/recent cough; hypertension-only with seasonal cold and no diabetes configuration; custom thyroid units/versions; empty records; service failure; expired/unauthorized session; partial/recovered report evidence and unavailable AI provider. Fixtures exercise UI contracts only.

## Limitations and unresolved original-checkout issue

- Real backend-connected authentication, RBAC, persisted mutations, notification routing and end-to-end report/AI acceptance remain **pending PR20**. Mocked responses cannot establish those results. No confirmed backend defect was identified.
- Physiological history is the backend-supported latest-30 view. Pain summaries use a labelled 30-day window. Period schedules show 30 periods and explicitly indicate older periods. Backend capacity errors remain errors, with date narrowing where supported; missing history is never treated as normal health.
- Cloud explanations, research inference, external email activation, hardware connectivity and the other role dashboards are intentionally not enabled. Existing legacy records remain unverified; no migration is performed.
- Pending retry bodies are memory-only and cleared on leaving the component/session. While an outcome is uncertain, retry the identical request before navigating or starting another action; after reload, review authoritative history before re-entering it.
- Dependency reuse uses the existing node_modules junction. An initial development server used Vite's default cache, which can refresh ignored cache files inside the linked dependency installation; subsequent development explicitly used worktree-local `dist/.vite-pr08`. No original source, environment file, package manifest, database or RAG artifact was edited by this continuation.
- The original checkout separately reports deletion status for `rag-llm/embeddings/trusted_medical/snapshot_c5fd4cb9206aafd7/index.faiss` and `rag-llm/embeddings/trusted_medical/snapshot_c5fd4cb9206aafd7/metadata.json`. The owner explicitly authorized leaving this status untouched while continuing PR08. **Unresolved, for owner investigation.** No assumption is made that permissions caused it. No restore, permission change, embedding regeneration, index rebuild, reset, clean or staging was attempted.

## Final preservation verification

`git diff --check` passed. The verified manifest is 41 intended frontend/documentation files; staged diff is empty. Backend code, package manifests, AuthGate, ProfilePage, ReportsPanel and api.js have no diff. Original and audit worktree Git statuses match the approved baseline (including the explicitly unresolved original FAISS deletion status); no original source/environment/RAG or audit file was edited by this continuation. See the dependency-cache caveat above rather than treating Git status as a byte-for-byte audit of ignored caches. No real patient data, credentials or invitation tokens were accessed or included. Browser screenshot identities, report files and all clinical values are deliberately synthetic.

## Rollback and publication

Owner authorized staging, commit, push and PR creation on 2026-12-26 after minimal safety checks. Merge remains unauthorized. Verification evidence is reused; no tests, build or screenshots were rerun for publication. If later merged and rollback is required, revert the reviewed PR08 commit through the normal feature-PR workflow; no database rollback is needed. For a selective rollback restore the pre-PR08 App imports/render branches, navigation selector and permission additions from the verified base, and remove only the PR08-added frontend files. Do not touch other worktrees or any FAISS artifacts.

Recommended commit: `feat(patient): integrate authorized patient portal and shared clinical components`

Recommended PR title: `PR08: Patient dashboard and shared clinical UI integration`

## Changed-file manifest

Total: **41 files**. Generated outputs, node_modules and caches are excluded.

- `docs/DEVELOPMENT_ROADMAP.md`
- `docs/GITHUB_ACHIEVEMENTS.md`
- `docs/PR08_PATIENT_PORTAL.md`
- `docs/PROJECT_PROGRESS.md`
- `docs/TESTING_GUIDELINES.md`
- `docs/pr08-screenshots/01-patient-desktop-mocked.png`
- `docs/pr08-screenshots/02-patient-mobile-mocked.png`
- `docs/pr08-screenshots/03-symptoms-pain-mocked.png`
- `docs/pr08-screenshots/04-monitoring-mocked.png`
- `docs/pr08-screenshots/05-thyroid-versions-mocked.png`
- `docs/pr08-screenshots/06-empty-monitoring-mocked.png`
- `docs/pr08-screenshots/07-conditions-notes-mocked.png`
- `docs/pr08-screenshots/08-medications-mocked.png`
- `docs/pr08-screenshots/09-alerts-notifications-mocked.png`
- `docs/pr08-screenshots/10-ai-citations-mocked.png`
- `docs/pr08-screenshots/11-reports-mocked.png`
- `docs/pr08-screenshots/layout-1440-mocked.png`
- `docs/pr08-screenshots/layout-360-mocked.png`
- `docs/pr08-screenshots/layout-390-mocked.png`
- `docs/pr08-screenshots/layout-768-mocked.png`
- `docs/pr08-screenshots/mobile-drawer-390-mocked.png`
- `docs/pr08-screenshots/mobile-medication-form-360-mocked.png`
- `docs/pr08-screenshots/mobile-trends-390-mocked.png`
- `frontend/src/App.jsx`
- `frontend/src/ClinicalCommands.jsx`
- `frontend/src/ClinicalEvidence.jsx`
- `frontend/src/ClinicalRead.jsx`
- `frontend/src/ClinicalRecords.jsx`
- `frontend/src/HealthAlertsPanel.jsx`
- `frontend/src/MedicationsPanel.jsx`
- `frontend/src/MonitoringRead.jsx`
- `frontend/src/PatientOverview.jsx`
- `frontend/src/SymptomsRead.jsx`
- `frontend/src/clinical.css`
- `frontend/src/clinicalCommands.js`
- `frontend/src/clinicalRead.js`
- `frontend/src/navigation.css`
- `frontend/src/permissions.js`
- `frontend/tests/clinicalCommands.test.js`
- `frontend/tests/clinicalRead.test.js`
- `frontend/tests/patient_browser.py`

## Compact developer handoff for PR09-PR11

- Entry and usage examples: `frontend/src/PatientOverview.jsx` and its mount in `frontend/src/App.jsx`. Props: `patientId`, `token`, `user`, `patient`, `latest`, `rows`, `onProfile`, `onNavigate`, optional `initialSection`, `history`, `medications`.
- Reusable domains: `frontend/src/SymptomsRead.jsx`, `frontend/src/MonitoringRead.jsx`, `frontend/src/HealthAlertsPanel.jsx` accept `{ patientId, token }`. `frontend/src/ClinicalRecords.jsx` and `frontend/src/MedicationsPanel.jsx` also accept `user`. `frontend/src/ClinicalEvidence.jsx` exports default `AIAssistance` and named `ReportEvidence`, both `{ patientId, token }`. Example: `<SymptomsRead patientId={patientId} token={token} />` inside the protected patient/session boundary.
- Read helpers: `frontend/src/ClinicalRead.jsx` exports `useClinicalRead(path, token)`, `ReadState({ resource, children, title })`, `PageControls({ offset, setOffset, count, size })`, `Trend({ title, points, unit })`, `Readings({ latest, rows })`. Data formatting/path helpers: `frontend/src/clinicalRead.js`; shared styles: `frontend/src/clinical.css`.
- API/protected scope: `frontend/src/api.js` (`api`, `beginProtectedScope`, `reportBlob`); use the existing lifecycle in `frontend/src/App.jsx`. Mount domains within that boundary and dispose on patient/session changes. Permissions remain centralized in `frontend/src/permissions.js`; backend authorization is mandatory.
- Mutations: `frontend/src/ClinicalCommands.jsx` (`useClinicalCommand(token, onRefresh)`, `CommandForm({ token, path, build, onSaved, children, label })`); payload/key helpers in `frontend/src/clinicalCommands.js`. Existing forms demonstrate `build(formValues)` returning the exact backend body. Preserve expected versions and identical body/key on uncertain retries; never simply enable patient forms for other roles.
- Synthetic fixtures and browser assertions: `frontend/tests/patient_browser.py`; focused contracts: `frontend/tests/clinicalRead.test.js`, `frontend/tests/clinicalCommands.test.js`. Fixtures are not production data or proof of backend acceptance.
- Read-only backend contract references under `backend/app/`: `symptom_episodes.py`, `pain_summaries.py`, `monitoring_configurations.py`, `periodic_measurements.py`, `diagnosis_review.py`, `medications.py`, `health_alert_api.py`, `ai_api.py`, `report_retrieval_api.py`, `permissions.py`; schemas: `symptom_schemas.py`, `monitoring_schemas.py`, `measurement_schemas.py`, `diagnosis_schemas.py`, `medication_schemas.py`. Alert/AI request models are in their route modules. See the endpoint matrix above; do not import database-backed routes to inspect them.
- Existing commands from repository root: `node --test frontend/tests/*.test.js`; `npm run build --prefix frontend`. Browser command: set `LIFORA_TEST_FRONTEND_URL` to the local production preview, then use the existing project `.venv/Scripts/python.exe -B frontend/tests/patient_browser.py`. The fixtures and database-free probes require no Docker/MongoDB; do not install dependencies or claim execution when the teammate's environment lacks the existing tools.
- Publication check: fetched origin/main still equals base `b793b07c17bc3c180eb34e071fd1e98173467376`; PR07 #15 is merged. No base divergence or merge conflict. Manifest remains 41 frontend/documentation files; prior synthetic screenshot privacy inspection is reused. Real backend acceptance remains PR20; FAISS and ignored Vite-cache caveats above remain unchanged.
