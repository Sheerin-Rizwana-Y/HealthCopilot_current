# Development roadmap

20 planned feature PRs, not a quota. Reorder dependencies to follow master requirements section 21 (backend before dependent UI); record any changes. PR01, PR02 and PR04 are merged (3/20 verified); PR03 is on hold. PR05 is implemented locally awaiting owner review. Each PR must be independently useful and tested.

| PR | Branch | Scope | Status |
|---|---|---|---|
| 01 | `fix/registration` | Registration validation and configuration protection | Merged #1 |
| 02 | `fix/report-upload` | Secure report upload/view/download, asynchronous indexing lifecycle and safe logs | Merged GitHub #2; verified 2026-12-05 |
| 03 | `fix/faiss-indexing` | Atomic index publication, locking, persistence, isolation and diagnostics | On hold by owner instruction |
| 04 | `feat/user-profiles` | Account profiles, settings and secure provisioning | Merged GitHub #3; verified 2026-12-06 at 9a5a512 |
| 05 | `feat/role-permissions` | Central backend/frontend authorization and patient isolation; no migration | Implemented/tested locally; uncommitted; owner review pending |
| 06 | `feat/auth-ui` | Responsive standalone authentication | Pending |
| 07 | `feat/sidebar` | Branding, compact navigation and settings | Pending |
| 08 | `feat/patient-portal` | Patient dashboard and self-reported history | Pending |
| 09 | `feat/caregiver-portal` | Caregiver observations and authorized workflows | Pending |
| 10 | `feat/family-portal` | Family dashboard and actual measurement trends | Pending |
| 11 | `feat/doctor-portal` | Doctor dashboard and clinical review | Pending |
| 12 | `feat/symptom-tracking` | Event-based symptom episodes and history | Pending |
| 13 | `feat/chronic-pain` | Prolonged pain and temporary illness lifecycle | Pending |
| 14 | `feat/personalized-monitoring` | Doctor-approved dynamic monitoring profiles | Pending |
| 15 | `feat/periodic-measurements` | Measurement entry, schedules and reminders | Pending |
| 16 | `feat/diagnosis-review` | Doctor verification and correction workflow | Pending |
| 17 | `feat/medication-management` | Medication permissions, schedules and adherence | Pending |
| 18 | `feat/health-alerts` | Unified alerts, deduplication and missed-dose rules | Pending |
| 19 | `feat/ai-integration` | Contextual RAG and validated ML inference | Pending |
| 20 | `test/system-integration` | Integration, research validation and documentation | Pending |

## PR02 acceptance scope
Inspect actual upload/storage/download authorization. Return promptly after validated durable storage; persist queued/processing/indexed/failed status, safe retry and recovery after restart. Avoid duplicate extraction and unnecessary copies where compatible; preserve existing documents and metadata. Use patient-scoped duplicate handling and safe logs. Show status and authorized view/download in UI; indexing failure must not prevent document access. Test invalid PDFs, size, duplicate/concurrent requests, cross-patient denial, worker failure/retry and restart. Coordinate index atomicity with PR03; do not introduce unsafe concurrent writers. Do not use an in-memory-only task as durable processing. Document migration, worker lifecycle and rollback.

PR02 verification and deployment limits are recorded in PROJECT_PROGRESS.md and PR02_REPORT_UPLOAD.md. Minimal shared locking and incomplete-publication detection were brought forward from PR03 because background indexing requires them; full atomic publication remains PR03.

PR04 evidence: [PR04_USER_PROFILES.md](PR04_USER_PROFILES.md). Merged roadmap count is **3/20**, with PR04/GitHub #3 confirmed merged; roadmap IDs are not GitHub PR numbers.

PR05 evidence and limitations: [PR05_ROLE_PERMISSIONS.md](PR05_ROLE_PERMISSIONS.md). PR03 remains on hold. No automatic continuation to PR06.
