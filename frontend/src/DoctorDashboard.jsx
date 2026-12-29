// Assigned-patient search adapted from Sarath / PR #21 (7ac104a).
import { useState } from 'react';
import PatientOverview from './PatientOverview.jsx';
import { searchPatients } from './doctor.js';

export default function DoctorDashboard({ patients, onSelect, ...props }) {
  const [query, setQuery] = useState('');
  const rows = searchPatients(patients, query);
  return <>
    <section className="panel"><h2>My patients ({patients.length})</h2>
      <label>Search by name or ID<input type="search" value={query} onChange={e => setQuery(e.target.value)} /></label>
      {!rows.length && <p>No assigned patients match.</p>}
      <ul>{rows.map(p => <li key={p.patient_id}><button className="secondary" aria-current={p.patient_id === props.patientId ? 'true' : undefined} onClick={() => p.patient_id !== props.patientId && onSelect(p.patient_id)}>{p.display_name || p.patient_id}</button></li>)}</ul>
    </section>
    <PatientOverview {...props}  />
  </>;
}
