# PR04 - User profiles and account management

Implemented locally on 2026-12-05. Roadmap PR04 is not a GitHub pull request number. The owner accepted implementation/test results and authorized commit, push and PR creation following final review. Merge remains unauthorized. Merged roadmap count: **2/20**. PR03 remains **on hold**.

## Verified base and workspace isolation

- GitHub PR #2 is MERGED, `mergedAt=2026-12-05T16:54:06Z`, merge `da87664a69f4848fb3344f66032cdabf4beed88f`: https://github.com/Sheerin-Rizwana-Y/HealthCopilot_current/pull/2.
- Approved `git fetch origin` completed. `feat/user-profiles` was created from verified `origin/main` at that merge in `D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_pr04`.
- `git status --short` was empty before copying reference instructions or implementing changes.
- Original `HealthCopilot_current` checkout remains on `docs/pr02-post-merge-verification`. Its modified PR01 document, untracked reference pack and apparent snapshot deletions remain untouched. No stash/reset/restore was used; no files in the original checkout are staged by this task.
- AGENTS.md, MASTER_REQUIREMENTS.md, GITHUB_WORKFLOW.md and LIFORA_UI_REFERENCE.pdf were copied into this worktree as local context. These untracked reference copies are **not PR04 feature changes** and should be excluded from a future proposed staging list unless separately approved. Both UI PDF pages were rendered and inspected.
- Existing root `.venv` is reused by absolute path. A local ignored `frontend/node_modules` junction reads the existing installed packages. No installation, configuration change or model download occurred.

## Existing problems and implemented behavior

There was no editable role-aware account profile. Registration stored the patient's phone on the patient document, while invitation activation could create users without a phone. Password changes lacked server confirmation checks and left previously issued tokens valid. Emergency contact editing was permitted for caregivers. Legacy technician patient assignments could reach general patient endpoints.

A shared **Profile & settings** page now offers a profile header, personal/contact details, account metadata, role-aware associations, editing, Save/Cancel, loading/error/success feedback and password changes. It reuses existing design styles, invitations, Admin account management and encryption. No dashboards, login layout, sidebar layout, diagnosis workflow, monitoring rules or AI modules were redesigned.

| Role | Profile functionality |
| --- | --- |
| All six roles | View/edit own full name, phone, optional DOB, gender and address; calculated age; read-only ID/email/role/status/timestamps; change own password |
| Patient | Actual assigned caregiver/family/doctor accounts and their status; read-only emergency contacts; latest 100 existing medical-history entries with stored source/verification state |
| Caregiver | Authorized linked patients, including multiple assignments; emergency contacts read-only |
| Family member | Authorized linked patients and accepted/assigned legacy relationship metadata when present; no redundant relationship input |
| Doctor | Optional hospital/clinic field and authorized linked patients |
| Admin | Own profile plus preserved User management, invitations, account status and assignment controls |
| Technician | Own profile; Admin-only invitation provisioning and retained-record deactivation; no patient medical access. No per-user technical assignment entity exists in the inspected schema |

Unverified history is not converted to a diagnosis. Medical history/report/monitoring records are preserved. Patient name and phone changes synchronize only the patient documents owned by that account; emergency-contact details are not overwritten.

## Editable and protected fields

`full_name` and `phone` are required on profile updates. Phone uses the existing explicit-country-code normalization. Optional fields are `date_of_birth`, `gender`, `address` and doctor-only `hospital_clinic`. Omitted optional fields are preserved; DOB can be cleared with null. DOB must be a valid date from 1900-01-01 through today; age is computed at read time, never stored. Gender allows female, male, other, prefer_not_to_say or empty.

Email, username/user ID, role, account status, patient IDs, password hash, age, timestamps and token version cannot be mass-assigned through the profile API. Email remains read-only because the application has no verified email-change workflow. Existing registration email normalization/duplicate checks and unique indexes are reused.

Responses use explicit field lists and never expose hashes, encrypted phone values, tokens or arbitrary internal fields. Profile responses have `Cache-Control: no-store`. Audit events reuse `admin_audit_logs`, recording actor/action/time and changed field names, not contact values, medical text or passwords. These controlled audit records are separate from application console logging.

## Linked-account architecture

`users.patient_ids` remains the authorization authority. Profile associations resolve those IDs against actual patient records, naturally deduplicating IDs and omitting unavailable patients. Patient care teams resolve actual users with assigned access, not submitted email addresses or pending contact forms. Deactivated care-team members remain visibly marked deactivated.

Public registration still creates only patients. Linked people activate their own one-time invitations and provide their own mandatory phone/password. Matching an existing email does not grant access or change its password: the existing Admin assignment flow remains required. Assignment uses `$addToSet`, validates the target role/account and now rejects missing patients. Invitation acceptance rejects unavailable patient associations instead of silently discarding them. Invalid technician patient-access grants are rejected. Historical technician associations can be retained during deactivation but confer no medical access.

## API changes

All profile routes require active authentication and expose no caller-selected user ID.

| Method/path | Contract |
| --- | --- |
| `GET /api/v1/profile` | Own allowlisted profile, dynamically computed age, phone availability and missing-required-field indicators |
| `PATCH /api/v1/profile` | Required full_name/phone plus permitted optional fields; returns saved profile |
| `GET /api/v1/profile/links` | Authorized patient summaries; role-specific care team, history, relationship or emergency-contact information |
| `POST /api/v1/auth/change-password` | Now requires current_password, new_password and confirm_password; success returns reauthenticate=true |
| `POST /api/v1/auth/invitations/accept` | Now requires phone in addition to token/password, including for previously issued pending invitations |
| Existing Admin user PATCH | Preserves deactivation records; invalidates sessions when role/status/assignments change; rejects new technician patient access |
| Existing patient endpoints | Technician denied medical access even with legacy patient IDs; patient list returns an empty list for technicians |
| Existing emergency-contact PUT | Only patient/Admin can edit; caregiver GET remains available for authorized patients |

Validation errors return 422; missing/expired/revoked authentication 401; forbidden fields/roles 403; unavailable resources 404/409; encryption unavailability 503. New password requirements preserve existing 10-128 character letter/number rules and reject reuse of the current password.

JWTs now carry a per-account version. Missing legacy versions mean zero. Password changes atomically update the hash and increment the version; all previous sessions, including the current one, must sign in again. Password updates compare the previously verified hash so concurrent changes cannot silently overwrite each other. React clears the token and displays a sign-in success message. Admin deactivation/reactivation also prevents reuse of prior tokens.

## Database, deployment, backup and rollback

No new collections or PR04 index migrations are required. Additive `users` fields are encrypted phone, DOB (ISO date string), gender, address, hospital_clinic, updated_at and token_version. Some were already supported as account metadata. Existing username/email uniqueness and invitation/contact/patient indexes remain in use.

Legacy accounts without a phone remain readable and are flagged for completion on the next profile edit. Only a patient-owned document can supply a legacy phone fallback; unaccepted contact data/email matches cannot. Unknown dates/timestamps are displayed as not recorded, not invented. Encryption failures are visible and do not expose ciphertext.

**No application database or .env was accessed/modified, and no application migration was run.** Tests create/drop only randomly named synthetic databases. Existing report-migration tests apply indexes only to their disposable fixtures.

Before an approved deployment:

1. Obtain explicit owner approval for application-database access and deployment. Securely back up the database and matching existing contact encryption key outside this repository; do not put credentials on a command line or in Git.
2. Restore that backup into a separate authorized environment and verify existing unique username/email indexes and any legacy duplicate-email condition. The existing startup routine can backfill email/create indexes; it was deliberately not run against the application database in this task.
3. Deploy backend/frontend together: invitation activation and password requests have additional required fields. Retain the existing encryption key; do not rotate it casually.
4. Collect missing legacy phones through account owners. No bulk fabricated backfill is proposed.

Rollback retains additive fields and all records; do not unset phone/profile fields or restore old password hashes. Redeploy the previous backend/frontend together only with approval. Because older backend versions ignore token_version, **rotate the JWT signing key as part of an approved rollback** to keep revoked sessions invalid. Do not revert the contact-encryption key. Cross-document user/patient display synchronization and audit writes are not a MongoDB transaction; after a database interruption, inspect the authorized account and retry as needed. The users profile remains authoritative.

## Tests and actual results

All Python commands used `D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe`, Python 3.13.5. Synthetic MongoDB: existing `lifora-pr02-test-api`, loopback 27028, Mongo 7; Docker inspection confirmed tmpfs data/config storage and no mounts. This pre-existing container was left running. Test-created databases are dropped by fixtures; API servers and Chrome are shut down by test cleanup. No application startup/seed hooks run. Installed Chrome is used with external host resolution blocked. Real cached MiniLM/FAISS tests run offline.

From the isolated worktree root:

```powershell
node --test frontend/tests/*.test.js
npm run build --prefix frontend
```

Final results: **9 passed, 0 failed** (410.514 ms); production build **passed**, 291 modules transformed (3.80 s).

From `HealthCopilot_pr04/backend`:

```powershell
$env:MONGO_URI='mongodb://127.0.0.1:27028'
$env:MONGO_DB='lifora_pr04_unused'
$env:LIFORA_TEST_MONGO_URI=$env:MONGO_URI
$env:SEED_DEMO_DATA='false'
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
$env:PYTHONUTF8='1'
$env:LIFORA_TEST_BROWSER='1'
$env:LIFORA_TEST_MODEL='1'
$env:LIFORA_TEST_CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe'
$env:LIFORA_TEST_SCREENSHOTS='D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_pr04/docs/screenshots/pr04'
& 'D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe' -B -m pytest tests -q -p no:cacheprovider --tb=short
```

Full suite: **84 passed, 0 skipped, 1 warning in 151.77 seconds**. Includes registration, all six profile roles, protected fields, mandatory phone, invalid/future DOB, calculated age, duplicate email, multiple associations, patient isolation, invitation authorization, password confirmation/current-password failures, revocation, technician provisioning/deactivation/retention, report upload/view/download/retry, offline indexing/restart and both browser workflows.

After final UI wording/password-success feedback and stronger legacy-JWT assertions, ran:

```powershell
& 'D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe' -B -m pytest tests/test_profiles.py tests/test_profiles_browser.py tests/test_account_registration_schemas.py -q -p no:cacheprovider --tb=line
```

Final affected-scope result: **34 passed, 0 skipped, 1 warning in 29.57 seconds**. Browser coverage uses real synthetic logins for all six roles and checks edit/cancel/save, invalid phone, server password error, confirmation mismatch, sign-out/revocation and 390px overflow. The full 84-test run preceded these final presentation/test-only changes; unrelated regressions were not redundantly rerun afterward.

Warning: installed Starlette/httpx TestClient deprecation, not a test failure; no dependency was installed to remove it. Initial evidence: first focused run had 6 failures because a Pydantic model validator marked an omitted doctor field as supplied; field validators corrected it. A local script encoding error and screenshot punctuation issue were corrected. Initial Node test execution hit sandbox `spawn EPERM`; the approved outside-sandbox rerun passed. These failures are not represented as passes. `git diff --check` passed after removing a trailing blank line.

Screenshots (synthetic accounts only): [doctor desktop](screenshots/pr04/profile-doctor-desktop.png), [patient mobile](screenshots/pr04/profile-patient-mobile.png).

## Added and modified feature files

- Backend: `app/profiles.py` (new), `app/auth.py`, `app/dependencies.py`, `app/main.py`, `app/schemas.py`.
- Backend tests: `tests/test_profiles.py` and `tests/test_profiles_browser.py` (new), `tests/test_account_registration_schemas.py` (repairs an existing false-positive password test).
- Frontend: `src/ProfilePage.jsx`, `src/profile.css`, `src/profileValidation.js`, `tests/profileValidation.test.js` (new); `src/AccountSecurity.jsx`, `src/AdminUsers.jsx`, `src/App.jsx`, `src/AuthGate.jsx`, `src/registrationValidation.js`.
- Documentation: this file, DEVELOPMENT_ROADMAP.md, PROJECT_PROGRESS.md, GITHUB_ACHIEVEMENTS.md, TESTING_GUIDELINES.md; two synthetic PNG screenshots.
- Copied reference files listed above are workspace context, not feature deliverables. Build assets/node_modules remain ignored. The PR04 publication allowlist excludes secrets, real patient data, dumps, generated indexes/caches, .env and copied local reference files.

## Manual acceptance checklist

- Sign in as each synthetic role and open Profile & settings. Check name/role/status, dates, missing fields and read-only email/ID.
- Edit/save personal fields, cancel an unsaved edit, clear an optional DOB, check age after saving, and try invalid phone/future DOB.
- Verify doctor-only hospital/clinic. Confirm non-doctors cannot submit it directly to the API.
- View linked patients/care teams; verify a pending invitation or unrelated email grants no access. Check multiple authorized associations and family relationship display.
- Verify emergency contacts are read-only for caregivers, including direct PUT denial; preserve report/history entries.
- Try incorrect current password and mismatch, then change password; verify all old sessions fail and new login works.
- As Admin, invite/activate/deactivate a technician; verify its account remains, login/access stops and old tokens stay invalid after reactivation.
- Inspect desktop/mobile layout and loading/failure feedback. Browser automation covers the principal cases, but broader keyboard/screen-reader review remains pending.

## Limitations and next action

Email changes and a technical-assignment management schema are not introduced. Missing legacy phones require owner-entered data. Profile/history reads are not a new diagnosis workflow. Existing email-index health, production deployment, backups, SMTP delivery, multi-document failure recovery and real-device testing were not exercised. PR03 and PR05-PR20 remain out of scope; no new clinical or AI claims are made.

Final pre-commit review: no blocking PR04 security issue found. Existing tests verify protected fields, role/association restrictions, current-password checks, legacy JWT revocation and retained-account deactivation. Both screenshots were visually checked against the synthetic browser fixture. Original checkout status matches preflight, and refreshed origin/main remains at the verified PR02 merge. No code changed during this review, so accepted test evidence remains applicable.

Next: review the GitHub PR/checks and await separate explicit approval before merge. PR03 remains on hold and PR05 is not started. Authorized commit: `Add secure role-aware user profiles and account settings`. Authorized PR title: `PR04: User profiles and account management`.
