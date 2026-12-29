// Searches only the backend-authorized list; it is not an access control.
export function searchPatients(patients, query) {
  const q = query.trim().toLowerCase();
  if (!q) return patients;
  return patients.filter(p => [p.display_name, p.patient_id].some(v => String(v ?? '').toLowerCase().includes(q)));
}
