# PR10: Family portal (partial, not merged)
Base: main 887c75a. PR09 is not merged and is not used.

Implemented: family_member overview reuses PR08 panels (readings, symptoms and pain, monitoring, medications, alerts; reports via existing page). Personal medication editing is hidden.

Authorization: backend require_patient_access enforces patient linkage. Hiding controls is UI only: the backend still permits family personal_medications.write and report upload.

Not implemented: activity feed, new layout, component/authorization/responsive tests, screenshots. No PR11 changes.
