# Lifora V3 – Patient Registration, Linked Contacts and Admin User Management

This is an additive patch for the existing `lifora_version_3` project. It adds patient self-registration, invitation-based linked accounts, self-service password changes, and an Admin user-management workspace. It does not reset MongoDB or replace the existing sensor, ML, RAG, report-ingestion, or emergency-monitoring pipelines.

## 1. Account rules

| Account role | How it is created | Initial patient access |
|---|---|---|
| Patient | Public patient registration | Automatically linked to the patient's own profile |
| Caregiver | Invitation created from patient registration or Admin workspace | Patient IDs in the invitation; Admin can change assignments |
| Family Member | Invitation created from patient registration or Admin workspace | Patient IDs in the invitation; read-only patient-record access |
| Doctor | Invitation created from patient registration or Admin workspace | Patient IDs in the invitation |
| Technician | Admin invitation only | No patient access by default; Admin controls any later assignment |
| Admin | Bootstrap account or Admin-issued invitation | Admin-level user and patient management |

- Public registration creates **Patient** accounts only. A visitor cannot select Admin or Technician.
- The patient registration form asks for caregiver, family-member and doctor details. These contacts do not receive passwords from the patient.
- Each new linked contact receives a separate one-time invitation and creates their own password when accepting it.
- Patient registration activates the Patient account immediately. Linked contact accounts activate only after invitation acceptance.
- If a linked contact email already belongs to a Lifora account, the system records the contact and tells the patient that an Admin must assign that existing account to the patient. It does not reset that person's password or create a duplicate account.
- An Admin can invite Caregivers, Family Members, Doctors, Technicians and additional Admins. Technician creation/deactivation is Admin-only.
- Users can change their own password after signing in. Admins cannot read existing passwords.
- Deactivation is a soft action; the user record remains in MongoDB. The API has no hard-delete operation.
- The last active Admin cannot be deactivated or demoted, and an Admin cannot deactivate or demote their own current account.

## 2. Role permissions enforced by the backend

- **Patient:** access only to their own patient ID; can submit symptoms, respond to eligible emergency check-ins, and maintain their emergency contacts.
- **Caregiver:** access only to assigned patient IDs; can manage readings, symptoms, history, reports, medicines, emergency contacts and caregiver emergency actions.
- **Family Member:** read-only patient-record access, with the ability to acknowledge an emergency notification or respond to an eligible check-in.
- **Doctor:** access only to assigned patient IDs; can update readings, symptoms, history, reports and medication records.
- **Technician:** read-only access to any patient IDs explicitly assigned by Admin. No patient assignment is given by the technician invitation form.
- **Admin:** manage all users, invitations, roles, account activation and patient assignments.

The current React workspace is still the existing Lifora patient/caregiver workspace. This patch adds the Admin user-management and Account Security views; it does not claim to create fully separate redesigned portals for every role.

## 3. Files in this patch

Copy the contents of this ZIP into the existing `lifora_version_3` folder, preserving the folder structure.

### Backend – replace existing files

- `backend/app/config.py`
- `backend/app/database.py`
- `backend/app/main.py`
- `backend/app/schemas.py`
- `backend/app/services/seed.py`

### Backend – add new files

- `backend/app/services/account_invitations.py`
- `backend/tests/test_account_registration_schemas.py`

### Frontend – replace existing files

- `frontend/src/App.jsx`
- `frontend/src/styles.css`

### Frontend – add new files

- `frontend/src/AuthGate.jsx`
- `frontend/src/AdminUsers.jsx`
- `frontend/src/AccountSecurity.jsx`

### Setup and configuration

- `ACCOUNT_REGISTRATION_ADMIN_SETUP.md`
- `ACCOUNT_MANAGEMENT_ENV.example`

The existing `frontend/src/api.js`, `frontend/src/main.jsx`, `frontend/index.html`, ML model files, RAG files, datasets, and sensor code are not replaced by this patch.

## 4. Installation

1. Stop the Lifora backend and frontend.
2. Make a backup of the project folder and MongoDB database.
3. Extract this patch into the existing `lifora_version_3` directory. Allow the listed files to be replaced and preserve the directory structure.
4. Open the project-root `.env` file. Add the optional settings from `ACCOUNT_MANAGEMENT_ENV.example`; do not replace your existing `.env` file.
5. Keep your existing `JWT_SECRET_KEY`, bootstrap Admin credentials and `EMERGENCY_CONTACT_ENCRYPTION_KEY`. Do not paste secrets into source code or share them in screenshots.
6. Start MongoDB, backend and frontend using the existing project commands.
7. Sign in with the existing bootstrap Admin account and open **User management**.

## 5. Optional email delivery

SMTP is optional. If it is not configured:

- Patient registration still creates the Patient account.
- Invitation links for new linked contacts are displayed once after registration so they can be shared securely with the intended contacts.
- Admin can create invitations and rotate pending invitation links in **User management**.

If SMTP is configured, invitation emails are sent automatically. `APP_PUBLIC_URL` must be the URL where the React frontend can be reached by the recipient (for local testing, `http://localhost:5173`). Invitation links expire after `INVITATION_EXPIRE_HOURS` and can be used once.

## 6. Database migration

At backend startup, `init_database()`:

- Backfills normalized `email` fields for existing users whose usernames look like email addresses.
- Creates a unique sparse email index when legacy data allows it.
- Adds indexes for patient-linked contacts, invitations and Admin audit records.

It does **not** drop collections, reset users, delete patient records, or clear sensor readings. If a legacy database contains duplicate email values, the backend logs an index warning and keeps running; resolve those duplicates before relying on the unique email index.

## 7. New API routes

- `POST /api/v1/auth/register` – public Patient registration and linked contact invitations.
- `POST /api/v1/auth/invitations/accept` – one-time invitation acceptance and password setup.
- `POST /api/v1/auth/change-password` – authenticated self-service password change.
- `GET /api/v1/admin/users` – Admin-only user directory.
- `GET /api/v1/admin/invitations` – Admin-only invitation directory.
- `POST /api/v1/admin/users/invite` – Admin-only role provisioning, including Technicians.
- `POST /api/v1/admin/invitations/{invitation_id}/link` – Admin-only invitation link rotation.
- `GET /api/v1/admin/patient-contacts` – Admin-only list of linked contacts whose email already belongs to a Lifora account.
- `POST /api/v1/admin/patient-contacts/{contact_id}/assign` – Admin-only assignment of an existing matching-role account to the patient.
- `PATCH /api/v1/admin/users/{username}` – Admin-only role, activation and patient-assignment management.

## 8. Security and limitations

- Passwords are stored using the existing scrypt password-hashing implementation.
- Invitation tokens are random, stored as SHA-256 hashes, expire and are invalidated after acceptance or rotation.
- Patient and contact phone numbers are encrypted using the project's existing `EMERGENCY_CONTACT_ENCRYPTION_KEY`. If that key is not configured, leave phone fields blank or configure a stable Fernet key before entering phone numbers. Do not change the key after data is stored.
- Patient email addresses are not verified by a separate email-verification flow. This patch uses invitation acceptance for linked contacts but does not implement forgotten-password email recovery.
- SMTP is optional and email delivery failures do not delete the account or invitation; an Admin can rotate and share a new link.
- The `doctor` role is assigned by invitation; the application does not verify professional registration or credentials.
- Before using real patient data, review privacy, consent, retention, access-control and applicable legal requirements. Lifora remains a project prototype, not a certified medical device.

## 9. Validation performed

The patch includes schema tests for normalized emails, duplicate contact roles, password requirements and technician invitation rules. The source files should also be compiled and the frontend production build run in the target Lifora environment after applying the patch. A live MongoDB/API integration test is not bundled because it requires your local database and `.env` configuration.
