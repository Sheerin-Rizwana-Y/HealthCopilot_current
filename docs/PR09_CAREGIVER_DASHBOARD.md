# PR09: Caregiver dashboard (partial, not merged)
Base: main 887c75a (PR08 merged via #16).

Implemented: caregiver overview reuses PR08 panels; symptom/pain episode creation via POST /api/v1/patients/{id}/symptom-episodes with Idempotency-Key. Existing caregiver forms are unchanged.

Not implemented: observation updates/resolution, periodic measurement entry, medication adherence recording, permission matrix, screenshots, new dashboard layout.

Backend gap: EpisodeCreate has no patient-reported/caregiver-observed field.

Rollback: revert this change.
