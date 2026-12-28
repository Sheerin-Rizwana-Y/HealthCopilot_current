import { useEffect, useState } from 'react';
import { Readings, useClinicalRead, ReadState } from './ClinicalRead.jsx';
import { patientPath, readable } from './clinicalRead.js';
import SymptomsRead from './SymptomsRead.jsx';
import CaregiverSymptoms from './CaregiverSymptoms.jsx';
import MonitoringRead from './MonitoringRead.jsx';
import ClinicalRecords from './ClinicalRecords.jsx';
import MedicationsPanel from './MedicationsPanel.jsx';
import HealthAlertsPanel from './HealthAlertsPanel.jsx';
import AIAssistance from './ClinicalEvidence.jsx';
import { visibleSections } from './family.js';
import { allowClinicalNavigation } from './clinicalCommands.js';

function OverviewSummary({ patientId, token, select }) {
  const domains = [['symptom-episodes?status=ongoing&limit=3', 'Recent symptoms', 'symptoms'], ['monitoring-configurations?status=active&limit=3', 'Configured monitoring', 'monitoring'], ['medication-records?limit=3', 'Medication summary', 'medications'], ['health-alerts?limit=3', 'Recent health alerts', 'alerts']];
  return <section className="clinical-grid">{domains.map(([path, title, destination]) => <Summary key={path} path={patientPath(patientId,path)} title={title} destination={destination} token={token} select={select} />)}</section>;
}
function Summary({ path, title, destination, token, select }) {
  const resource = useClinicalRead(path, token);
  return <article className="clinical-card"><h3>{title}</h3><ReadState resource={resource} title={title}>{data => { const rows = Array.isArray(data) ? data : data.items; return <>{!rows.length && <p>No records in this view; absence does not imply normal health.</p>}{rows.map((row,i) => <p key={i}>{row.name || row.configuration?.parameter_name || row.title || readable(row.category)} - {readable(row.status)}{row.dose != null ? ` - ${row.dose} ${row.dose_unit}` : ''}</p>)}<p>Up to three records; open details for the full paginated view.</p></>; }}</ReadState><button className="secondary" onClick={() => select(destination)}>Open {title.toLowerCase()}</button></article>;
}
export function ClinicalNotice({ token, tab }) {
  const [message, setMessage] = useState('');
  useEffect(() => { const handler = event => { if (event.detail.token === token) setMessage(event.detail.message); }; window.addEventListener('lifora-clinical-command', handler); return () => window.removeEventListener('lifora-clinical-command', handler); }, [token]);
  useEffect(() => { setMessage(''); }, [tab]);
  useEffect(() => { const clear = () => setMessage(''); window.addEventListener('lifora-clinical-navigation', clear); return () => window.removeEventListener('lifora-clinical-navigation', clear); }, []);
  return message ? <p className="scope-status" role="status">{message}</p> : null;
}
export default function PatientOverview({ patientId, token, patient, latest, rows, onProfile, onNavigate, user, initialSection = 'readings', history = [], medications = [] }) {
  const [section, updateSection] = useState(initialSection);
  useEffect(() => { updateSection(initialSection); }, [initialSection]);
  const setSection = next => { if (next === section || allowClinicalNavigation()) updateSection(next); };
  useEffect(() => { window.dispatchEvent(new Event('lifora-clinical-navigation')); }, [section]);
  const props = { patientId, token, user };
  return <div className="clinical-portal"><section className="welcome-row"><div><h2>{patient?.display_name || 'Your health overview'}</h2><p>{user?.role === 'patient' ? 'Your recorded health information.' : 'Recorded health information for this associated patient.'} Missing records do not establish normal health.</p></div><button className="secondary" onClick={onProfile}>View your profile</button></section>
    <nav className="clinical-sections" aria-label="Health overview sections">{visibleSections(user?.role, [['readings','Readings and trends'],['symptoms','Symptoms and pain'],['monitoring','Personalized monitoring'],['records','Conditions and notes'],['medications','Medications'],['alerts','Alerts and notifications'],['ai','AI assistance']]).map(([id,name]) => <button key={id} className="secondary" aria-current={section === id ? 'page' : undefined} onClick={() => setSection(id)}>{name}</button>)}<button className="secondary" onClick={() => onNavigate('reports')}>Medical reports</button></nav>
    {section === 'readings' && <><Readings latest={latest} rows={rows} /><OverviewSummary patientId={patientId} token={token} select={setSection} /></>}
    {section === 'symptoms' && (user?.role === 'caregiver' ? <CaregiverSymptoms {...props} /> : <SymptomsRead {...props} />)}{section === 'monitoring' && <MonitoringRead {...props} />}{section === 'records' && <><ClinicalRecords {...props} /><details className="panel"><summary>Legacy unverified history</summary>{!history.length && <p>No legacy entries recorded.</p>}{history.map(row=><article className="clinical-card" key={row.id}><h4>{row.name}</h4><p>Legacy unverified - {row.category}</p><p>{row.details}</p><p>{row.reported_on}</p></article>)}</details></>}{section === 'medications' && <><MedicationsPanel {...props} /><details className="panel"><summary>Legacy unverified medications</summary>{medications.filter(row=>row.schema_version!==2).map(row=><p key={row.id}>{row.name}: {row.dosage_text} - {row.schedule_text} - Legacy unverified</p>)}</details></>}{section === 'alerts' && <HealthAlertsPanel {...props} />}{section === 'ai' && <AIAssistance {...props} />}
  </div>;
}
