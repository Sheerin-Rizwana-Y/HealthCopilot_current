## Finalization review - 2026-12-06

Owner authorized commit, push and PR creation. Scoped final authorization/privacy review found no blocking issue; no code changes or test reruns were needed. Reused 109 passing backend/integration/browser tests, 11 passing frontend tests and the successful production build. Publication is limited to the 25 PR05 source/test/documentation/synthetic screenshot files; local reference copies, secrets and patient/index artifacts are excluded. Next: review the PR and checks; merge requires separate owner approval. PR03 remains on hold; PR06 is not started. Merged count remains 3/20 until merge verification.

# PR05 - Role-based access control and permissions

## Status and verified base

Implemented in the approved isolated worktree `D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_pr05`, branch `feat/role-permissions`, on 2026-12-06. **3/20 development features are merged**: roadmap PR01 (GitHub #1), PR02 (#2), PR04 (#3). PR05 is uncommitted and unmerged. **PR03 remains on hold.**

`git fetch origin` succeeded. `gh pr view 3 --json state,mergedAt,mergeCommit,url` verified MERGED at `2026-12-05T18:38:33Z`, commit `9a5a5121d86a7be366b5ce96d3ed04bb917822c5`: https://github.com/Sheerin-Rizwana-Y/HealthCopilot_current/pull/3. The new branch starts at that fetched origin/main. `git status --short` was empty before copying local instructions and starting implementation. Original main was not switched, pulled, reset, or edited; its unrelated documentation and restricted FAISS snapshot paths remain untouched. Shared remote-tracking refs were refreshed by the approved fetch.

Read the repository instructions, master requirements, roadmap, progress, testing, GitHub workflow/achievement ledger and PR04 handoff. Both UI reference PDF pages were rendered and inspected. Existing styles, sidebar layout, auth UI and dashboards were preserved. Local reference copies are not proposed publication files.

## Problems identified

- Admin bypassed all patient checks and inherited medical/report/RAG access without an explicit requirement granting clinical access.
- Patient assignment IDs were trusted without checking actual patient ownership, including profile-linked history. A mistaken association could expose another patient's records.
- Every authenticated account could read system diagnostics. Missing roles had a caregiver display fallback; pending/unknown-role account handling was inconsistent.
- Write rules were scattered; caregivers could create medications and enter diagnosis-category history, while patient/family medication entry was unavailable. Doctor adherence access needed an explicit read-only rule.
- Frontend exposed patient selection, Add Reading, system status and other action controls inconsistently. Asynchronous patient loads could populate state after a patient switch; logout did not clear every form/list.
- Validation errors could echo submitted values. RAG exceptions and invitation tracebacks could disclose private details. Permission denials lacked consistent private audit records.
- Administrator demotion/deactivation used a non-atomic count check. Concurrent account changes needed conflict detection.

## Implemented permission matrix

All medical Yes grants require a currently active account and authorized patient scope. Patient means owned record plus current assignment; caregiver/family/doctor mean assigned/linked IDs. Admin does not receive medical access through a legacy patient assignment. Technician never receives patient identifiers or medical data through a legacy assignment.

| Implemented capability | Patient | Caregiver | Family | Doctor | Admin | Technician |
|---|---|---|---|---|---|---|
| Own profile/password | Yes | Yes | Yes | Yes | Yes | Yes |
| Patient directory (scoped; Admin minimal; Technician empty) | Yes | Yes | Yes | Yes | Yes | Yes |
| Health/history/alerts/contacts/adherence/RAG reads | Yes | Yes | Yes | Yes | No | No |
| Report list/status/view/download | Yes | Yes | Yes | Yes | No | No |
| Report upload/retry | Yes | Yes | Yes | Yes | No | No |
| Existing manual measurements | No | Yes | No | Yes | No | No |
| Existing unverified observations | Yes | Yes | No | Yes | No | No |
| Existing reported history (diagnosis category: Doctor only) | Yes | Yes | No | Yes | No | No |
| Create existing unverified medication record | Yes | No | Yes | Yes | No | No |
| Record existing adherence events | No | Yes | No | No | No | No |
| Edit emergency contacts | Yes | No | No | No | No | No |
| Record responsiveness | Yes | Yes | Yes | Yes | No | No |
| Acknowledge emergency | No | Yes | Yes | Yes | No | No |
| Resolve after physical safety verification | No | Yes | No | No | No | No |
| Acknowledge rule alert | No | Yes | No | Yes | No | No |
| User/invitation/association administration and audit | No | No | No | No | Yes | No |
| Operational system status | No | No | No | No | Yes | Yes |

The patient directory returns only ID, display name, synthetic/status/creation metadata. Admin uses it for account associations; Technician receives an empty list. Doctor manual reading and report upload/retry retain existing authorized functionality. Family symptom/history reads preserve remote monitoring; Family cannot record measurements. Caregivers can add unverified history/observations but cannot use the diagnosis category. Only Doctor can use that existing category, and it still remains **unverified**: no diagnosis-confirmation workflow was added.

Medication creation reuses the existing endpoint, records actor and role provenance, and stays unverified for every role. There are no prescription edit/delete/discontinue APIs in this PR; users cannot submit protected prescription or verification fields. Existing records are not reclassified. Doctor reads adherence through the existing GET API; only Caregiver records adherence events. Patient/family medication deletion and full prescribing workflows remain future scope.

## Future permissions (documentation only)

| Future capability | Authorized role/scope | Restrictions |
|---|---|---|
| Symptom episodes, recurrence and chronic pain updates | Assigned Caregiver; Patient self-report where specified | Family/Doctor read; not a confirmed diagnosis |
| Periodic BP/glucose/thyroid measurements | Assigned Caregiver | Patient/Family cannot enter; authorized care roles read |
| Confirm/correct/reject diagnosis and add clinical notes | Assigned Doctor | Other roles cannot confirm; preserve reporter and reviewer identity |
| Personalized policies, clinical thresholds, monitoring schedules | Assigned Doctor approval | No Patient/Caregiver/Family/Admin/Technician clinical changes; AI cannot activate |
| Prescribe/modify/discontinue medication | Assigned Doctor | Patient/Family manage only permitted personal non-prescribed records |
| Medication administration/adherence | Assigned Caregiver writes; Doctor reads | No inference that an unrecorded dose is missed |
| Assigned device connectivity/maintenance | Assigned Technician, authorized Admin operations | Minimize identifiers; no medical report, medication or private RAG access |

These are **not runtime grants or placeholder APIs**. No new clinical, symptom-episode, monitoring, hardware or medication-management module was implemented.

## Authorization architecture

`backend/app/permissions.py` holds the six-role matrix and explicit endpoint-to-permission registry. FastAPI's global `authorize_request` dependency covers the main application and included profile router. Unregistered API handlers fail closed. A route-coverage test checks every APIRoute; a dynamically added unknown handler is rejected before execution. Route names must remain unique and every future route needs an explicit policy and tests. Public health/login/registration/invitation flows are explicitly listed; the two existing device routes retain their separate service-token check.

`get_current_user` uses the existing signed JWT and reloads the account on each request. It requires explicit `is_active=True`, a recognized role, active approval status when present, and the PR04 token version. Missing legacy approval status is compatible only with explicit active status; missing active status or role denies access. Frontend role claims are never trusted. Missing old token_version remains zero as in PR04.

`patient_query` is shared by list/profile association reads. `require_patient_access` checks a real patient record against that scope before sensitive queries; nested report/alert/medication/emergency queries include both patient and resource IDs. Patients additionally require `owner_username == authenticated username`. Unknown/unassigned patient IDs return the same 403 message. Authorized-but-missing nested resources return 404 without disclosing another patient's resource. Revoked associations are read afresh on the next request, including report downloads and RAG calls. In-flight requests are not retroactively recalled.

Admin can invite/provision permitted accounts, manage account status and care-team assignments, and inspect operational status/audit records. Public registration remains patient-only. Privileged invitation activation verifies the issuing Admin is still active. Admin/Technician invitations cannot carry medical associations. Patient roles cannot be converted to/from other roles through the account editor, and patient assignments must be owned records. New Technician patient grants remain forbidden; legacy grants are retained without conferring access.

To avoid concurrent removal of every administrator, the application now rejects **all Admin deactivation/demotion**, including self-removal; any such operation needs a separately reviewed maintenance procedure. Non-Admin deactivation retains records and invalidates prior tokens as in PR04. Account writes compare the previously read role, active state and token version; stale concurrent edits return 409. Admin account responses never include password hashes.

## API permission mapping

All existing application API routes were inspected; the sole added endpoint is `GET /api/v1/admin/audit`. The global guard also covers new routes. Public OpenAPI documentation and health endpoints contain no patient records.

| Method | Existing/new API path | Permission |
|---|---|---|
| GET | `/api/v1/health` | `Public (validated existing workflow)` |
| POST | `/api/v1/auth/login` | `Public (validated existing workflow)` |
| GET | `/api/v1/auth/me` | `self` |
| POST | `/api/v1/auth/register` | `Public (validated existing workflow)` |
| POST | `/api/v1/auth/invitations/accept` | `Public (validated existing workflow)` |
| POST | `/api/v1/auth/change-password` | `self` |
| GET | `/api/v1/admin/users` | `admin` |
| GET | `/api/v1/admin/invitations` | `admin` |
| GET | `/api/v1/admin/patient-contacts` | `admin` |
| POST | `/api/v1/admin/patient-contacts/{contact_id}/assign` | `admin` |
| POST | `/api/v1/admin/users/invite` | `admin` |
| POST | `/api/v1/admin/invitations/{invitation_id}/link` | `admin` |
| PATCH | `/api/v1/admin/users/{username}` | `admin` |
| GET | `/api/v1/patients` | `patients.list` |
| POST | `/api/v1/patients` | `admin` |
| GET | `/api/v1/patients/{patient_id}` | `medical.read` |
| GET | `/api/v1/patients/{patient_id}/dashboard` | `medical.read` |
| GET | `/api/v1/patients/{patient_id}/vitals` | `medical.read` |
| POST | `/api/v1/patients/{patient_id}/vitals` | `vitals.write` |
| POST | `/api/v1/devices/ingest` | `Device service token` |
| GET | `/api/v1/devices/alert-state` | `Device service token` |
| GET | `/api/v1/patients/{patient_id}/emergency` | `medical.read` |
| GET | `/api/v1/patients/{patient_id}/emergency-events` | `medical.read` |
| GET | `/api/v1/patients/{patient_id}/emergency-contacts` | `medical.read` |
| PUT | `/api/v1/patients/{patient_id}/emergency-contacts` | `contacts.write` |
| POST | `/api/v1/patients/{patient_id}/emergency-events/{event_id}/respond` | `emergency.respond` |
| POST | `/api/v1/patients/{patient_id}/emergency-events/{event_id}/acknowledge` | `emergency.acknowledge` |
| POST | `/api/v1/patients/{patient_id}/emergency-events/{event_id}/resolve` | `emergency.resolve` |
| GET | `/api/v1/patients/{patient_id}/symptoms` | `medical.read` |
| POST | `/api/v1/patients/{patient_id}/symptoms` | `symptoms.write` |
| GET | `/api/v1/patients/{patient_id}/history` | `medical.read` |
| POST | `/api/v1/patients/{patient_id}/history` | `history.write` |
| GET | `/api/v1/patients/{patient_id}/reports` | `reports.read` |
| POST | `/api/v1/patients/{patient_id}/reports` | `reports.write` |
| GET | `/api/v1/patients/{patient_id}/reports/{report_id}` | `reports.read` |
| POST | `/api/v1/patients/{patient_id}/reports/{report_id}/retry` | `reports.write` |
| GET | `/api/v1/patients/{patient_id}/reports/{report_id}/download` | `reports.read` |
| GET | `/api/v1/patients/{patient_id}/reports/{report_id}/view` | `reports.read` |
| GET | `/api/v1/patients/{patient_id}/alerts` | `medical.read` |
| POST | `/api/v1/patients/{patient_id}/alerts/{alert_id}/acknowledge` | `alerts.acknowledge` |
| GET | `/api/v1/patients/{patient_id}/medications` | `medical.read` |
| POST | `/api/v1/patients/{patient_id}/medications` | `medications.write` |
| POST | `/api/v1/patients/{patient_id}/medications/{medication_id}/events` | `adherence.write` |
| GET | `/api/v1/patients/{patient_id}/medication-events` | `medical.read` |
| POST | `/api/v1/patients/{patient_id}/explain` | `medical.read` |
| GET | `/api/v1/system/status` | `system` |
| GET | `/api/v1/admin/audit` | `admin` |
| GET | `/api/v1/profile` | `self` |
| PATCH | `/api/v1/profile` | `self` |
| GET | `/api/v1/profile/links` | `self` |

All protected success/error responses use `Cache-Control: no-store`. HTTP 401 means missing/expired/inactive/revoked authentication; 403 means forbidden permission/scope; 404 means an unavailable resource inside an authorized scope; 409 means an account conflict or prohibited ownership/Admin transition; 422 means invalid input. Request schemas continue to forbid extra fields. Validation responses omit submitted input and exception context. Manual measurements force manual provenance rather than accepting a spoofed ESP32 source.

## Frontend behavior

`permissions.js` centralizes role capabilities and page access. Navigation and page rendering both check permissions. This application uses state-driven tabs, not a URL router; a URL cannot select an unauthorized tab, and the render guard supplies an access-denied message for an invalid tab. Patient selector is available only to caregiver/family/doctor. Admin and Technician start in Profile & settings and have no clinical navigation. Unauthorized forms/buttons, diagnosis options, adherence controls and emergency actions are hidden. Admin controls match backend restrictions without changing the page layout.

A keyed Session boundary remounts on patient change/logout and cross-tab account-token changes. It clears patient lists, forms, pending explanations, emergency state and report object URLs. Old asynchronous responses update only the unmounted workspace, not the new patient/account. The account permission-loading state prevents clinical rendering before authentication completes. Requests use no-store. Authentication failures and authorization `Access denied` responses clear the session with a sign-in notice; ordinary feature failures (for example synthetic-only upload mode or unavailable RAG) remain visible without forcing logout. Browser polling detects revoked care associations.

## Audit and privacy

The existing `admin_audit_logs` collection records actor, controlled action/permission, timestamp and outcome. Administrative changes retain their existing audit actions with field names/counts rather than patient IDs. Permission failures and protected writes add sanitized audit events. No request URL, medical/report text, password, token or API key is recorded. Duplicate records can occur because an operation and its authorization check are separate events.

The new bounded Admin-only audit endpoint returns only actor/action/outcome/timestamp, hiding legacy details/targets and any historical payload fields. Existing stored audit records are not rewritten. If security audit persistence is unavailable, denial still succeeds and a generic warning is emitted; there is no external monitoring service. Configure deployment access/proxy logs to omit patient-bearing URLs (run Uvicorn with `--no-access-log`); production logging infrastructure was not modified or audited.

## Database compatibility, deployment and rollback

No new collections, indexes, migrations or permission/relationship records. Reuse users.role/is_active/approval_status/token_version/patient_ids, patients.owner_username and existing audit/report/clinical collections. Newly created history/medication rows add `created_by` and accurate role provenance; existing rows remain unchanged. Audit outcome is additive. PR01/PR02/PR04 structures and research artifacts are preserved.

No application database, patient record, actual .env, migration, or private FAISS snapshot was opened or changed. Tests use random disposable databases and temporary generated PDFs/indexes. Multi-patient report tests temporarily enable the upload flag **in their fixture only**, because the unchanged production synthetic-only gate accepts only demo_patient; every test input remains synthetic.

Before any separately approved deployment: back up application MongoDB and uploads/index storage using existing operational procedures, verify recovery in an isolated copy, inventory missing patient ownership mappings with the owner, and deploy frontend/backend together. Legacy patients missing owner_username remain inaccessible to patient accounts until an explicitly approved mapping correction; never infer ownership from an email/name or grant access as a fallback. There is no automatic backfill or migration command for PR05. The earlier PR02 report queue-index migration remains separately required; this PR does not run it on application data.

Rollback: redeploy the PR04 backend/frontend together from `9a5a512`, preserving additive provenance/audit fields and all records. Do not drop collections, restore old passwords, clear token versions, or touch indexes/research artifacts. Rollback reintroduces the previous broader Admin/role access and must receive explicit security review. A rollback older than PR04 also needs approved JWT signing-key rotation to prevent revived sessions. No rollback or deployment was performed.

## Automated verification

Existing project `.venv` only; no dependencies, browser drivers, models or packages installed. Synthetic MongoDB uses existing `lifora-pr02-test-api`, Mongo 7, localhost 27028, tmpfs data/config, no mounts; it was already running and remains running. Test fixtures drop only their own random databases. API/browser tests disable lifespan/seed hooks. Chrome uses external-host blocking and no driver download. Offline report-worker tests use cached MiniLM/FAISS and temporary storage, not application indexes. Authorization RAG tests replace inference with a synthetic response to prove the boundary; they do not claim cloud/model integration.

From the worktree root:

```powershell
node --test frontend/tests/*.test.js
npm run build --prefix frontend
```

Final frontend unit tests: **11 passed, 0 failed, 0 skipped** (172.8874 ms). Final production build: **passed**, 292 modules, 1.77 s.

From `HealthCopilot_pr05/backend`:

```powershell
$env:PYTHONUTF8='1'
$env:MONGO_URI='mongodb://127.0.0.1:27028'
$env:MONGO_DB='lifora_pr05_unused'
$env:LIFORA_TEST_MONGO_URI=$env:MONGO_URI
$env:SEED_DEMO_DATA='false'
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
$env:LIFORA_TEST_BROWSER='1'
$env:LIFORA_TEST_MODEL='1'
$env:LIFORA_TEST_CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe'
$env:LIFORA_TEST_SCREENSHOTS='D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_pr05/docs/screenshots/pr05'
& 'D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe' -B -m pytest tests -q -p no:cacheprovider --tb=short
```

Final full backend/integration/browser/worker suite: **109 passed, 0 failed, 0 skipped, 1 warning in 109.73 s**.

One installed Starlette/httpx TestClient deprecation warning remains; no dependency change was made. Previous completed full run: **107 passed, 0 skipped, 1 warning, 130.09 s**, before final privacy/concurrency refinements. Earlier full run: **100 passed, 6 failed, 1 warning, 182.13 s**; all six failures were the new report fixture using SYN-A under the demo_patient-only gate, fixed in the isolated fixture. Focused diagnostic run `python.exe -B -m pytest tests/test_permissions.py -x -q -p no:cacheprovider --tb=short`: **12 passed, 1 failed**, same fixture issue. An early command used the wrong editing cwd; its background test output was not retained as accepted evidence. A Windows default-decoding script error and one Admin JSX build error were corrected, then rebuilt successfully. Sandbox Docker/PDF access failures were rerun with approval. No failures are counted as passes.

Coverage: all six authenticated roles and unauthenticated requests; assigned/unassigned/multiple/revoked associations; forged patient assignments; missing legacy ownership/status; nested IDORs; denied manual readings and emergency-contact edits; diagnosis/protected profile fields; medication/adherence separation; role/status escalation; Admin provisioning and retained technician deactivation; concurrent Admin removal denial; report upload/list/view/download/retry and worker crash/restart; private RAG access and safe exceptions; audit/error privacy; default-deny new routes; PR01 registration, PR04 profiles/password/session regressions; deterministic alert/emergency tests; Chrome role navigation, patient selector/Add Reading restrictions, delayed patient switching and form clearing, revoked access/logout, report viewing/downloading, and 390px profile/report layout.

## Manual verification checklist

- [ ] On a synthetic deployment, sign in as each of the six roles; inspect navigation, permitted pages and direct API denial.
- [ ] Patient has no selector/Add Reading/diagnosis option; cannot access a second patient's IDs or report URLs.
- [ ] Caregiver can measure/observe/record adherence only for assigned patients; emergency contacts read-only; no prescription or diagnosis creation.
- [ ] Family can remotely read linked records, upload reports and add personal medication records; no measurement entry.
- [ ] Doctor can review assigned clinical/history/report/RAG/adherence records and permitted existing writes; no adherence buttons or unrelated user controls.
- [ ] Admin can provision/deactivate a Technician, manage care assignments and read audit/system status; cannot read medical records or disable/demote an Admin.
- [ ] Technician sees profile/system status only; old patient assignments reveal neither IDs nor medical access.
- [ ] Tamper with URL/body/query IDs for reports, alerts, medications and emergency events; confirm scope and nested ownership enforcement.
- [ ] Switch patients during a delayed explanation, enter unsaved notes, then switch/logout; confirm old data and object URLs disappear. Verify cross-tab logout/account change.
- [ ] Revoke an association or deactivate an account; next request/poll denies access and clears sensitive state.
- [ ] Review encrypted-contact availability, legacy ownership completion and retained historical records before approved deployment.
- [ ] Review keyboard/screen-reader usability and real deployment proxy/access-log configuration. Broader manual accessibility acceptance remains pending.

Automated browser checks cover the principal synthetic flows; unchecked items are owner/manual deployment acceptance, not fabricated completed checks.

## Screenshots (synthetic only)

- [Patient role](screenshots/pr05/permissions-patient-desktop.png)
- [Technician role](screenshots/pr05/permissions-technician-desktop.png)
- [Caregiver after patient switch](screenshots/pr05/permissions-caregiver-patient-switch.png)
- [Doctor profile regression](screenshots/pr05/profile-doctor-desktop.png)
- [Patient mobile regression](screenshots/pr05/profile-patient-mobile.png)

## File manifest

New: `backend/app/permissions.py`, `backend/tests/test_permissions.py`, `backend/tests/test_permissions_browser.py`, `frontend/src/permissions.js`, `frontend/tests/permissions.test.js`, this document, five PNGs under `docs/screenshots/pr05/`.

Modified: `backend/app/dependencies.py`, `backend/app/main.py`, `backend/app/profiles.py`, `backend/app/schemas.py`, `backend/app/services/reports.py` (remove duplicated role constant), `backend/tests/test_reports.py` (ownership fixture and stricter Admin policy), `frontend/src/App.jsx`, `frontend/src/AdminUsers.jsx`, `frontend/src/ReportsPanel.jsx`, `frontend/src/api.js`, `docs/PROJECT_PROGRESS.md`, `docs/DEVELOPMENT_ROADMAP.md`, `docs/TESTING_GUIDELINES.md`, `docs/GITHUB_ACHIEVEMENTS.md`.

Local copied instructions/reference material (`AGENTS.md`, `docs/MASTER_REQUIREMENTS.md`, `docs/GITHUB_WORKFLOW.md`, `docs/LIFORA_UI_REFERENCE.pdf`) are untracked context, excluded from proposed feature publication. Existing dependencies/build outputs remain ignored. No secrets, real patient files, generated production indexes or .env are proposed.

## Security limitations and handoff

- Role authorization is enforced at API entry and patient-scoped query boundaries; direct database access and internal worker credentials remain trusted service access. Existing device endpoints use a shared service token, not per-device assignments; device provisioning/rotation/assignment hardening is future hardware scope. Technician user tokens cannot substitute for that service token.
- No database-level row security or cross-document transaction was introduced. Authorization is checked per request, not continuously during an already authorized in-flight operation. Concurrent Admin account edits are compare-and-set protected; wider account/invitation/association workflows retain their existing multi-document failure-recovery limits.
- Legacy ownerless patients fail closed for patient login access. The UI defaults to the first owned/assigned patient for Patient accounts; it does not offer patient switching.
- API clients now lose blanket Admin medical access and must handle explicit 403. This is deliberate: master requirements section 13 grants account/operational administration, not medical privileges.
- Audit storage failure emits a generic warning; no durable audit-outage queue or rate limiting is introduced. The existing deployment logging setup needs owner review. Existing browser localStorage token storage is unchanged.
- Production backups, application DB/index migration, SMTP delivery, live Groq calls, hardware, accessibility certification and live patient validation were not performed. No model retraining, feature-schema or clinical threshold changes. PR03 remains on hold.
- Full diagnosis review, prescriptions, personal-medication removal, chronic symptom episodes and technical assignments do not exist as new modules in PR05. Existing API reads are not claims that those future workflows are complete.

Proposed commit: `Enforce centralized role and patient permissions`.
Proposed PR title: `PR05: Role-based permissions and patient data isolation`.
Stop after implementation/testing. Await explicit owner approval before staging/commit, push or PR creation; merge needs separate approval. No files are staged; no commit, push, PR creation or merge was performed. Final `git diff --check` passed. Original checkout status matches preflight (modified PR01 document, untracked reference pack and the same access-related apparent snapshot deletions); no original file changes were made.
