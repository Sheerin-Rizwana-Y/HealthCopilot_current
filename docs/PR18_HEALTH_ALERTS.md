# PR18 - Unified Health Alerts and Notification Management

Implementation checkpoint: 2026-12-14. Backend only, isolated `HealthCopilot_pr18`, branch `feat/health-alerts`. Base `50664cb` is the verified merge of PR17 / GitHub #10 (implementation `258c11c`). No staging, commit, publication, merge or deployment is authorized by this implementation request. Original checkout and FAISS snapshots are preserved. PR03 remains on hold; PR19 is not started.

## Implementation and existing architecture

PR18 adds a patient-scoped unified view, recipient-owned read/acknowledgement records, routine preferences, deterministic routine alert evaluation and a separately runnable durable delivery worker. It reuses PR05 authorization, PR14 historical configurations, PR15 UTC periods and PR17 authoritative medication summaries. It does not infer diagnoses or medication outcomes from symptoms, pain, measurements, conditions, legacy medication events or medicine-box signals.

Existing `emergency_events`, the emergency state engine and its `notification_jobs`/Twilio pipeline remain unchanged. Their threshold detection, sensor ingestion, response timeout, escalation, cooldown, retry generation, snooze/rearm and recovery rules retain ownership of emergency decisions. PR18 projects existing emergency events live using `emergency:<event_id>`; it never copies them into the routine queue. Existing `alerts` are projected using `legacy:<ObjectId>`. Existing APIs remain available. The generic legacy projection intentionally excludes the original message and internal fields. It creates no new follow-up rule.

The existing account invitation service supplies SMTP configuration, but it is not evidence that an account's destination is verified. Routine email reuses those settings through a separate minimal-message transport. No new provider or dependency is installed. Existing emergency delivery/contact encryption is not routed through the routine worker. No clinical notes are read or included in templates; PR16 private notes retain their original access policy.

## Data architecture and capacity

| Collection | Purpose and identity |
| --- | --- |
| `unified_health_alerts` | One routine clinical event; SHA-256 of patient, module and authoritative source event ID as `_id`/`alert_id` |
| `alert_recipients` | Own read/ack state and action history; hash of alert and username |
| `routine_notification_jobs` | One recipient/channel delivery per alert; hash of alert, username and channel |
| `routine_notification_preferences` | Own in-app/email settings; hash of username |
| `alert_evaluation_status` | Latest per-medication/configuration evaluation state; hash of module and source ID |
| `alert_worker_state` | Durable activation/backfill floor, stream cursors, source leases and operational heartbeat |

These names deliberately avoid the existing emergency delivery collection. All correctness uniqueness uses MongoDB's built-in unique `_id` index. No replica-set transaction is required. Event, receipt and job insertions are individually idempotent; later evaluation recovers partial multi-document writes. Changes use versioned compare-and-replace, retrying contention at most 12 times. Recipient mutations require expected version and an `Idempotency-Key` of 8-128 letters/digits/underscore/hyphen. Exact retries return current valid state without duplicate history; changed payloads conflict. Scope/session authorization runs before retry handling.

Event, recipient, preference and job histories are append-only within their document. Audit entries retain safe snapshots of lifecycle, source references/version, recipient state and delivery-attempt fields so prior values remain available after updates. Candidate documents exceeding 15 MiB fail explicitly; nothing is truncated. There is no archival/reset workflow. A source capacity error is isolated and recorded as failed/unknown evaluation, never as eligibility or source invalidation. Delivery is blocked when fresh source evaluation fails. Other records continue. History saturation must be investigated before resuming affected work; no manual history deletion is supported.

No required schema/data migration. New collections are additive and created by writes. Optional performance indexes can be reviewed without connecting to any database:

```powershell
# From HealthCopilot_pr18/backend; uses the existing project environment.
& 'D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe' -B -m app.migrate_health_alerts
```

The plan covers patient/time and source lookups, recipient lookups, job-state scans and evaluation status. `--apply` is a separately approved deployment action, not executed against the application database in PR18. The new worker does not need a new unique-index migration to be safe.

## Categories, lifecycle and visibility

| Category | Severity | Routine recipients |
| --- | --- | --- |
| `physiological_emergency` | Existing engine severity | Existing external emergency routing remains unchanged; current CARE users get the safe in-app projection |
| `measurement_due` | `reminder` | Currently assigned caregiver(s) |
| `measurement_overdue` | `reminder` | Assigned caregiver(s) and owning patient |
| `medication_non_adherence` | `warning` | Currently linked family member(s) and assigned doctor(s) |
| `health_follow_up` | Legacy high -> warning, medium -> reminder, low/unknown -> informational | Existing legacy event visibility for current CARE users; no new external jobs |

Clinical views allow current patient owner, assigned caregiver, linked family and assigned doctor to inspect permitted patient alerts, even when they are not routine notification recipients. Inbox/receipt actions are restricted further by the recipient policy. Admin and technician can inspect only aggregate operational health; they have no clinical alert access. All six roles can manage their own routine preferences. Account active/approval state, current patient association and patient ownership are checked on requests and delivery attempts. Historic prescriber/reporter identities, invitations and stale contact entries do not grant delivery rights. Multiple current recipients are supported; missing recipients produce `no_authorized_recipient`, not successful delivery.

Event lifecycle is `open -> resolved` on a matching measurement, or `open -> invalidated` on authoritative inapplicability. Revalidation can reopen the same event identity if the source becomes valid again, retaining all receipts and delivery evidence. Due -> overdue changes category on the same event. A failed/incomplete evaluation does not falsely close an event; `evaluation_state=failed` and `routing_state=evaluation_unavailable` make uncertainty explicit.

Recipient state is independent: `unread -> read -> acknowledged` or directly to acknowledged; a later read cannot downgrade acknowledgement. One user's action never affects another user's state. Acknowledgement does not resolve a measurement, alter adherence or clear an emergency, suppress escalation, change thresholds or claim recovery. Event history is source-controlled; there is no arbitrary resolve/delete/send API.

## Measurement schedule policy

The adapter uses `measurement_schedule.segments`, `applicable`, `period_index`, `boundary` and `period` directly. Each event preserves configuration ID, historical version and period ID, with UTC start inclusive/end exclusive. Current period is due; an incomplete period becomes overdue only at its end. A valid PR15 reading resolves only its stored matching historical configuration/version/period, including retrospective entry. Completing the current period cannot clear older overdue periods.

Active edits become applicable at PR15's next old-frequency boundary. Pending versions superseded before activation follow PR15 segment semantics. Deactivation prevents new reminders and invalidates incomplete cut-short periods; genuinely completed historical intervals remain overdue until actually reported. No reminders are generated for future activation, continuous sensors or as-needed configurations. Parameter thresholds/ranges are neither interpreted as new emergencies nor modified.

UTC is PR15's explicit limitation. Browser/medication local timezones must not reinterpret these period boundaries. A separate approved migration would be required for patient-local monitoring schedules.

First activation persists a fixed lookback floor (`started_at - backfill_days`, default 7 days). Only periods ending after that floor are considered for initial/new reminder creation, including a currently open long period that started before it. At most 200 periods per configuration are inspected per evaluation, newest first, including completed periods in the budget. Older omitted periods produce `state=incomplete`, never a claim that they were completed or absent. All already-created alerts are reconciled through a separate durable stream, even if their periods fall outside the creation window. There is no exhaustive historical obligation ledger or automatic deep backfill. Operators must review incomplete evaluations before claiming historical coverage. The fixed floor cannot be silently moved by changing an environment variable after activation.

## Medication eligibility and corrections

PR18 calls PR17 `medication_schedule.summarize` for each `schema_version=2` medication. The sole policy is `four-confirmed-daily-calendar-days-v1`: eligibility starts on the fourth consecutive fully reported missed local calendar day of an active daily medication. Missing/incomplete reports, Taken, Skipped, Refused, weekly/irregular schedules and PRN retain PR17 semantics. Closed courses, unverified legacy events and medicine-box events cannot create eligibility. PR18 does not implement a competing streak algorithm.

Source references retain medication identity/version, policy, streak length/start/latest missed date and authoritative `eligibility_event_id`. The current eligible streak is evaluated at startup even if its start predates the measurement backfill floor; historical ended streaks are not backfilled. Repeated days in the same streak retain the same event and recipient/channel jobs. A genuinely distinct subsequent streak can generate a new event.

Before creation/reconciliation and each delivery, fresh authoritative eligibility must match the event ID. Corrections, schedule changes and closure invalidate stale events; unsent jobs are cancelled on their delivery scan. Already delivered/unknown jobs and recipient history are retained, with the corrected event status visible. Messages already accepted cannot be recalled.

A correction can move the start of an overlapping streak. The new event links `related_alert_id`; prior delivered/unknown outcomes suppress repeat recipient/channel delivery across that correction chain. The check is repeated immediately before delivery, not only when creating the job. A predecessor still processing defers the replacement attempt for five minutes, then rechecks its durable outcome; an interrupted sending predecessor is reconciled to unknown before any automatic resend. Chain traversal is bounded at 100 and fails explicitly if exceeded/cyclic. No automatic reset or duplicate resend is attempted. Distinct non-overlapping later streaks have no such suppression.

PR17 full-course capacity/query failures are isolated per medication. `/health-alert-evaluations` exposes the failed source and timestamp to authorized clinical readers, while operational APIs expose only aggregate failures. Failed/unknown summaries must never be treated as eligible or silently suppress other medications. A later successful evaluation can recover the event. Failed source evaluations leave unsent jobs retryable, with zero provider attempts until validation succeeds.

## Delivery, preferences and recovery

In-app defaults on; routine email defaults off, and global external delivery is disabled. Routine preferences never alter emergency delivery or hide the live emergency projection. Clinical patient views remain available regardless of routine preferences.

A job stores no destination/contact body. At send time it loads the current user, association and preferences. Routine email additionally requires `email_verified is True`, a nonempty current email and exact `email_verified_address == email`. The existing project has no complete trusted verification workflow for these fields; ordinary profile/alert APIs cannot set them. External activation therefore remains blocked pending separately approved verification provisioning and deployment. An invitation or existing email alone is insufficient.

The email body only says a routine notification is available and directs the user to sign in. It contains no patient identity, medical details, private notes or authentication link/token. SMTP settings are reused; SMS/WhatsApp are not added. Fake transports return `accepted`, `retry`, `permanent` or `unknown` for tests. No test invokes the real SMTP sender.

Job transitions:

- `pending/failed/suppressed -> processing` only through atomic versioned claim, a unique token and a bounded lease (default 120 seconds, minimum 60).
- The worker revalidates source/recipient/channel before persisting the send boundary and incrementing provider attempts.
- In-app availability or provider acceptance yields `delivered`. For email this means provider acceptance, not carrier delivery or user receipt; the reason explicitly states that distinction.
- Explicit temporary pre-acceptance failure yields `failed`, then exponential backoff 30, 60, 120... seconds capped at 3600; default maximum 3 provider attempts. Exhaustion/permanent rejection is `cancelled`.
- Missing configuration, unverified destination, preferences/global disabling yield `suppressed`, with periodic five-minute reconsideration and no provider attempt.
- Source invalidation or revoked authorization yields `cancelled`. These terminal jobs are not automatically resurrected if an association/source later returns; the event's in-app view remains source/current-authorization controlled. Delivered jobs never auto-resend.
- An expired prepared lease can be reclaimed. An expired email lease after the persisted send boundary becomes `unknown`; it is never blindly retried. Exceptions/lost acknowledgement after sending also produce unknown. In-app retries are safe because the receipt identity is deterministic.

SMTP has no provider-enforced idempotency guarantee. A stable Message-ID assists correlation only. Exactly-once external delivery is not claimed. Unknown outcomes need separately approved operator reconciliation; there is no unsafe resend endpoint. An unavoidable small race remains between the last source/authorization read and external provider acceptance. MongoDB and SMTP cannot share a transaction; subsequent reconciliation exposes corrections but cannot recall accepted messages.

## Worker operation and bounds

No worker is started from FastAPI processes. The separate worker supports graceful SIGINT/SIGTERM shutdown, `--once`, bounded source/event/job streams, persisted `_id` cursors and per-record failure isolation. Overlapping evaluators use source leases and deterministic IDs; cursor CAS may repeat work, never silently advance over an unexamined batch. Lower IDs inserted after a cursor are picked up on wrap. Stream IDs use the homogeneous deterministic string identities written by PR14/PR17/PR18; arbitrary manual mixed-type IDs are unsupported.

Each scan processes at most the configured batch (default 50, 1-200); reaching the end wraps the cursor. `--once` performs one bounded pass, not an assertion that every record has been processed. Repeated passes are required for larger datasets. Sources, recipients and jobs reconcile independently so partial writes recover without transactions. Individual errors increment sanitized operational failure counts and/or per-source statuses. Database-wide failure exits the worker; a supervisor/operator must restart it. Source evaluation leases expire after 120 seconds. Audit/capacity limits remain explicit and are not bypassed during recovery.

Safe default configuration in `.env.example`:

```dotenv
ROUTINE_ALERT_WORKER_ENABLED=false
ROUTINE_EXTERNAL_ENABLED=false
ROUTINE_ALERT_INTERVAL_SECONDS=60
ROUTINE_ALERT_BATCH_SIZE=50
ROUTINE_ALERT_BACKFILL_DAYS=7
ROUTINE_ALERT_LEASE_SECONDS=120
ROUTINE_ALERT_MAX_ATTEMPTS=3
```

`backfill_days` is clamped to 0-30, interval is at least 5 seconds, attempts 1-10. Existing SMTP variables remain unchanged. Before any approved synthetic/manual invocation, explicitly select an isolated test Mongo URI/database; never rely on a default application connection:

```powershell
# Example only; do not activate against application data during implementation.
$env:MONGO_URI='mongodb://127.0.0.1:27028'
$env:MONGO_DB='lifora_pr18_manual_synthetic'
$env:ROUTINE_ALERT_WORKER_ENABLED='true'
$env:ROUTINE_EXTERNAL_ENABLED='false'
& 'D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe' -B -m app.health_alert_worker --once
# Omit --once only for an explicitly approved supervised deployment.
```

The default-disabled invocation exits 2 without evaluating data. Operational status provides last evaluation heartbeat, stale detection (more than twice the configured interval), enabled flags and aggregate states. It does not certify an external process is alive: a stale heartbeat is a warning even when the stored state says running. Logs never include patient IDs, addresses, source text or provider exception bodies.

## API contracts

All routes require the existing bearer session. Existing PR05 middleware enforces active/current sessions and no-store responses. Dates require timezone offsets. List envelopes are `{total, offset, items}`; default limit 50/max 200. Alert/inbox offsets are 0-10000; history/evaluation offsets 0-100000. Lists fail 422 rather than truncate if more than 10000 source events would be scanned; narrow the date range. Inbox scopes over 1000 patients require selecting a patient. Counts are exact within these bounds. Unread-count has the same bound and may require patient selection; do not display zero on a 422/error.

| Method/path below `/api/v1` | Contract |
| --- | --- |
| GET `/patients/{patient_id}/health-alerts` | Current clinical view; optional category, severity, lifecycle, start inclusive/end exclusive creation timestamps, offset, limit |
| GET `/patients/{patient_id}/health-alerts/{alert_id}` | `{alert, own_notification}`; own notification is null for a clinical viewer who is not a recipient |
| GET `/patients/{patient_id}/health-alerts/{alert_id}/history` | Paginated safe lifecycle history; no other recipient/contact/provider metadata |
| POST `/patients/{patient_id}/health-alerts/{alert_id}/receipt` | Own read/ack only; expected_version >= 0, action read/acknowledge, Idempotency-Key |
| GET `/notifications` | Current recipient inbox; optional patient_id, category, severity, lifecycle, state unread/read/acknowledged, start/end, offset/limit |
| GET `/notifications/unread-count` | `{count}`; optional patient_id; includes permitted open/closed unread events |
| GET `/notification-preferences` | Own `{in_app, email, version}` defaults true/false/0 |
| POST `/notification-preferences` | Own strict booleans, expected_version >=0 and Idempotency-Key |
| GET `/patients/{patient_id}/health-alert-evaluations` | Latest per-source complete/incomplete/failed state and evaluated_at; paginated |
| GET `/notifications/operations` | Admin/technician aggregate worker/jobs/evaluation status only |

Public alert fields: `alert_id`, `patient_id`, `category`, `severity`, `title`, `message`, `source_module`, `source_event_id`, `source_reference`, `source_version`, `created_at`, `occurred_at`, `updated_at`, `status`, `reason`, `version`, `recipient_policy`, `routing_state`, `evaluation_state`, `related_alert_id`. Routine histories store responsible actor internally, but the clinical history projection omits actors; emergency history exposes only time/type. The adapter never exposes original private/provider/contact fields.

Synthetic receipt request (initial own version is 0):

```http
POST /api/v1/patients/SYN-A/health-alerts/<alert-id>/receipt
Authorization: Bearer <session>
Idempotency-Key: synthetic-read-001
Content-Type: application/json

{"expected_version":0,"action":"read"}
```

```json
{"state":"read","version":1,"alert_id":"<alert-id>"}
```

Synthetic preferences request:

```json
{"expected_version":0,"in_app":true,"email":false}
```

Synthetic detail excerpt (IDs shown as placeholders; production IDs are deterministic hashes):

```json
{
  "alert": {
    "alert_id":"<stable-event-hash>", "patient_id":"SYN-A",
    "category":"medication_non_adherence", "severity":"warning", "status":"open",
    "source_module":"medications", "source_event_id":"<PR17-eligibility-id>", "source_version":1,
    "source_reference":{"kind":"medication","id":"<medication-id>","streak_start_date":"2026-12-08","latest_confirmed_missed_day":"2026-12-11","confirmed_missed_day_streak":4,"policy":"four-confirmed-daily-calendar-days-v1"},
    "evaluation_state":"complete", "routing_state":"authorized_recipients"
  },
  "own_notification":{"state":"unread","version":0,"delivery":[{"channel":"email","status":"suppressed","reason":"external_disabled","attempts":0,"next_attempt_at":"2026-12-12T07:05:00Z","updated_at":"2026-12-12T07:00:00Z"}]}
}
```

Only the current recipient's safe per-channel status is projected, not job IDs, lease tokens, commands, destinations or another recipient's details. Legacy/emergency projections have no routine delivery jobs and `source_version=null`. Recipient state never claims emergency external delivery succeeded.

Errors follow existing JSON detail conventions: 401 inactive/stale session, 403 scope/role/recipient denial, 404 unavailable within permitted scope, 409 expected-version/idempotency/capacity contention, 422 invalid filters/requests/query bounds. Mutation retries must reuse the same key and identical body; on a genuine version conflict refresh and submit a new deliberate action/key.

## Frontend and PR19 handoff

No dashboard, sidebar, authentication or frontend source changes. Integration remains pending review of PR06-PR11.

- Patient: clinical own-patient alerts and overdue recipient inbox; due measurements can be seen in the clinical view. Read/ack controls only for own notifications. Distinguish critical emergency engine events from routine reminders.
- Caregiver: assigned patient due/overdue list; navigate the source configuration/period into the existing actual measurement form. Acknowledge cannot complete a measurement. Preserve the existing emergency action workflow.
- Family: linked patient medication warnings and emergency projection; show corrected/invalidated state even if a previous message was delivered. Do not label missing adherence as confirmed missed.
- Doctor: assigned patient clinical history, medication warnings and monitoring references; use the existing source APIs for clinical review, not alert mutations.
- Admin/technician: operational aggregate health only, without a patient list of clinical events or delivery destinations.

A shared bell uses `/notifications` and unread-count, with accessible text labels for category, severity, lifecycle and own state; do not rely only on color. Handle loading/empty/error/incomplete evaluations separately. A failed count is unknown, not zero. Paginate explicitly; show a date-narrowing action for 422 bounds. Expose suppressed/unknown email outcomes accurately and distinguish provider acceptance from confirmed receipt. Clear request caches, selected source IDs and pending mutations on patient switch/logout; discard late responses from the prior scope. Refresh on 409 and stop rendering stale patient information on 401/403. Reading or acknowledgement never displays a resolved/recovered badge without source confirmation.

Future PR19 may retrieve the same authorized minimal alert category, severity, lifecycle, source ID/reference/version, evaluation state and corrected/invalidated status. It must independently authorize source retrieval, especially private PR16 notes. Alerts are context, not diagnostic instructions or proof of administration. AI must not change lifecycle/thresholds, generate authoritative emergencies, send messages, suppress deterministic alerts or infer missing measurements/adherence. No AI/RAG/FAISS/model code changes are part of PR18.

## Rollback and limitations

Stop routine workers and disable both routine flags before rollback. Allow active send attempts to settle; retain all jobs, receipt/history, activation floor and source records. A sending lease or unknown SMTP outcome must not be reset/replayed automatically. Previously accepted external messages cannot be recalled. Retain data for audit and future compatible resumption; do not drop collections or reset cursors/activation to provoke fresh backfill. Deploying PR17 removes the new alert API but does not require changing source records or the independent emergency pipeline. Reconcile retained jobs against fresh sources/current recipients before any later restart.

Rolling back farther than PR17 must retain safe medication projections and structured-event guards, or disable affected legacy/hardware medication endpoints before deployment over structured medication data. A rollback must never allow structured medication documents/internal metadata to leak or bypass validated adherence. No destructive downgrade migration is supplied.

Remaining limits: frontend integration deferred; UTC-only PR15 monitoring; bounded/non-exhaustive historical backfill; PR17 full-course limits; finite 15 MiB audit histories and no archival tooling; no trusted account email-verification workflow yet; external delivery disabled/unactivated; SMTP unknown outcomes need manual approved investigation; final validation-to-send race; terminal cancellations do not auto-requeue after restored source/association; no quiet hours, SMS/WhatsApp integration or automatic clinical follow-up inference. Routine processing is eventually consistent with sources; APIs expose the last evaluated routine state while emergencies are projected live. Worker/supervisor deployment and optional indexes need separate approval.

## Changed files and verification

New backend files: `health_alert_store.py`, `health_alert_sources.py`, `health_alert_evaluator.py`, `health_alert_delivery.py`, `health_alert_api.py`, `health_alert_worker.py`, `migrate_health_alerts.py`; new `backend/tests/test_health_alerts.py`. Existing changes: `backend/app/config.py`, `main.py` (router registration only), `permissions.py`, `.env.example`; this handoff and the four progress/roadmap/testing/achievement documents. No dependency, frontend source, emergency implementation, hardware or AI changes.

All database-backed tests used the existing tmpfs-only `lifora-pr02-test-api` on `127.0.0.1:27028`, with no host data mounts. Fixtures created random `lifora_pr04_test_*` synthetic databases and dropped only their own databases. TestClient deliberately did not start application lifespan/seed hooks. The existing Python environment and frontend dependency junction were reused; nothing was installed. All routine external transport calls were fake; the real SMTP sender was forbidden by the fixture.

Commands from `HealthCopilot_pr18/backend`:

```powershell
$env:LIFORA_TEST_MONGO_URI='mongodb://127.0.0.1:27028'
& 'D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe' -B -m pytest tests/test_health_alerts.py tests/test_permissions.py tests/test_monitoring_configurations.py tests/test_periodic_measurements.py tests/test_medications.py tests/test_emergency_rules.py tests/test_emergency_state.py -q --tb=short -p no:cacheprovider
```

Result: **191 passed, 0 failed, 0 skipped, 1 warning in 243.94s** (56 PR18 cases plus 135 affected regressions). The initial PR18-only run had 48 passes and two fixture failures in 111.05s: an unsupported `sensor` label instead of the existing `device` source, and an expectation of Z rather than the API's equivalent +00:00 UTC serialization. Only those fixture expectations were corrected; the combined run passed.

After adding immutable audit snapshots and two explicit audit/emergency-independence cases:

```powershell
& 'D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe' -B -m pytest tests/test_health_alerts.py -q --tb=short -p no:cacheprovider
```

Result: **58 passed, 0 failed/skipped, 1 warning in 115.52s**. The final delivery review added fresh predecessor checks so correction-related notifications wait for an in-flight predecessor, plus one regression case. Only the affected tests were then rerun:

```powershell
& 'D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe' -B -m pytest tests/test_health_alerts.py -q --tb=short -p no:cacheprovider -k 'delivery or correction or backoff or interrupted or partial_multi'
```

Result: **19 passed, 40 deselected, 0 failed/skipped, 1 warning in 40.18s**. There are **59 distinct passing PR18 cases + 135 unchanged passing regressions = 194 distinct backend cases**; repeat runs are not added together. The warning is the existing Starlette TestClient/httpx deprecation. No dependency change was made to suppress it. Unrelated AI/report-worker/hardware/browser suites were not rerun.

Frontend commands, each executed once using existing dependencies:

```powershell
# Worktree root:
node --test frontend/tests/*.test.js
# Worktree frontend directory:
npm.cmd run build
```

Results: **11 tests passed, 0 failed/skipped**, 255.25ms; **production build passed, 292 modules**, 8.08s. No build warning was emitted. Generated dist and the dependency junction remain ignored and are not deliverables.

The database-free index plan succeeded (five optional indexes), OpenAPI generation succeeded (91 paths), and the route/default-deny check passed within the permissions suite. Final `git diff --check` and explicit whitespace checks for new untracked files passed. No staging, commit, push, PR, production connection, external notification, source/hardware/AI modification outside PR18 or dependency installation occurred. The disposable MongoDB test container was stopped after testing; Docker Desktop remains available.

## Manual acceptance checklist

- [ ] Approve the backend diff and API handoff before any publication/deployment.
- [ ] Use synthetic isolation to run multiple bounded worker passes; inspect incomplete/failed evaluations and cursor wrap.
- [ ] Confirm three missed days produce no alert, fourth produces one, same streak stays one, and a correction invalidates it without erasing prior delivery.
- [ ] Verify historical overdue periods remain after a current reading; late reporting resolves only its period.
- [ ] Verify deactivation, active edits, future/PRN/continuous exclusions and UTC boundaries.
- [ ] Verify patient/role/recipient isolation, revoked associations and independent read/ack state.
- [ ] Confirm routine acknowledgement never clears an emergency or suppresses existing escalation.
- [ ] Verify default-off external delivery, verified-contact gating, retry limits and unknown-outcome recovery with fake transport.
- [ ] Confirm rollback preserves histories and PR17 structured medication guards.
- [ ] Review frontend integration separately after PR06-PR11; do not start PR19 automatically.

## PR18 finalization review - 2026-12-14

Owner authorized final review, intended-file staging, commit, push and PR creation targeting main; merge and deployment remain prohibited. Fresh origin/main remains `50664cb`, the verified PR17 / GitHub #10 merge and PR18 base.

Focused source review found no blocking issue in patient/role/session isolation, emergency independence and separate queues, historical PR15 identities and due/overdue reconciliation, authoritative medication eligibility/correction chains, current recipients, independent receipts, private-note exclusion, CAS claims/leases/send-boundary recovery, durable cursors/partial writes, idempotency or BSON limits. Ordinary registration, profile and preference schemas forbid extra verification fields and cannot establish trusted email verification. Worker and external delivery defaults remain disabled.

Edge-case conclusions: corrections invalidate pending events and defer replacement delivery while a predecessor is processing; final source/recipient checks prevent known invalid/revoked sends, subject to the documented unavoidable validation-to-provider race. Reopened events preserve their identities/history; terminal cancelled jobs do not auto-requeue for restored recipients. A crash after the external send boundary becomes unknown without automatic replay. Existing overdue alerts outside initial backfill still reconcile independently; omitted never-created periods remain explicitly incomplete. Source failures block pending delivery without false resolution; concurrent evaluations recover through leases, deterministic identities and CAS.

No implementation fixes or new test runs were required. Reused actual evidence: **194 distinct backend passes, 11 frontend passes and successful production build (292 modules)**; one existing Starlette/httpx warning. No required schema/data migration. Trusted email verification, supervised worker deployment, bounded historical backfill, terminal cancellation and frontend integration remain limitations. Rollback must stop workers/disable routine flags, preserve alert/receipt/job/audit history, never replay unknown sends, and retain PR17 medication projections/structured-event guards when rolling back farther.

Only the 17 intended PR18 source/test/example-configuration/documentation files are included. No actual environment files, secrets, patient data, generated artifacts or unrelated references are included. Original checkout remains untouched. No application DB access, real notification, worker activation, PR03 resumption or PR19 work. Next: PR/CI and owner acceptance review; do not merge automatically. Merged roadmap count remains 10/20; PR18 is not counted as merged and no badge award is claimed.

---
