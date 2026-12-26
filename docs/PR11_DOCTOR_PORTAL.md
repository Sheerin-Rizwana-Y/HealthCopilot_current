# PR11: Doctor portal (partial, not merged)
Base: main 887c75a. PR09 and PR10 are not merged and are not used.

Implemented: doctor overview adds a searchable assigned-patient list and reuses PR08 panels (records, readings, symptoms, monitoring, medications, alerts, AI). Existing doctor forms are unchanged. PR08 files are not modified.

Access: backend patient_query limits doctors to their patient_ids; require_patient_access returns 403 otherwise.

Not implemented: monitoring configuration and prescription editing, pending-review queue, status filters, new layout, authorization/component/responsive tests, screenshots.

Limitation: the reused header wording is patient-oriented.

Rollback: revert the commit.
