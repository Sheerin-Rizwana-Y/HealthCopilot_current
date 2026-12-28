import { DiagnosisCreate, DoctorReview, DoctorNote, SelectField } from './DoctorForms.jsx';
import { allowClinicalNavigation } from './clinicalCommands.js';
import { useState } from 'react';
import { formatDate } from './api.js';
import { patientPath, readable } from './clinicalRead.js';
import { useClinicalRead, ReadState, PageControls } from './ClinicalRead.jsx';
import { CommandForm, Field } from './ClinicalCommands.jsx';
import { conditionPayload, conditionLabel } from './clinicalCommands.js';
import { can } from './permissions.js';

export function RecordHistory({ path, token, note = false }) {
  const [offset, setOffset] = useState(0);
  const read = useClinicalRead(path + `?offset=${offset}&limit=20`, token);
  return <ReadState resource={read} title="Record history">{rows => <>{!rows.length && <p>No history in this page.</p>}{rows.map((row, i) => <article className="clinical-card" key={row.version || i}><h4>Version {row.version} - {readable(row.action)}</h4><p>{formatDate(row.recorded_at)} - {readable(row.actor_role)} - {row.actor}</p><p>{row.reason || 'No reason recorded.'}</p>{row.references?.map((ref,j)=><p key={j}>Reference: {readable(ref.kind)} - {ref.record_id} {ref.version ? `version ${ref.version}` : ''}</p>)}{note ? <p>{row.snapshot?.text}</p> : <><p>{row.snapshot?.name} - {readable(row.snapshot?.verification_status)} - {readable(row.snapshot?.status || row.snapshot?.clinical_status)}</p><p>{row.snapshot?.description || row.snapshot?.instructions}</p>{row.snapshot?.adherence_id && <><p>Actual administration: {formatDate(row.snapshot.actual_at)} - Scheduled: {formatDate(row.snapshot.scheduled_at)}</p><p>{row.snapshot.notes}</p></>}{row.snapshot?.dose != null && <p>Dose {row.snapshot.dose} {row.snapshot.dose_unit} - {row.snapshot.route} - {readable(row.snapshot.schedule?.kind)} {row.snapshot.schedule?.times?.join(', ')} ({row.snapshot.schedule?.timezone})</p>}</>}</article>)}<PageControls offset={offset} setOffset={v=>allowClinicalNavigation()&&setOffset(v)} count={rows.length} /></>}</ReadState>;
}
function Conditions({ patientId, token, user }) {
  const [offset, setOffset] = useState(0), [selected, setSelected] = useState(null);
  const [filter,setFilter]=useState('');
  const path = patientPath(patientId, 'medical-conditions');
  const read = useClinicalRead(path + `?offset=${offset}&limit=20` + (filter ? `&verification_status=${filter}` : ''), token);
  const refresh = () => { setSelected(null); read.retry(); };
  return <section className="panel"><h3>Medical conditions</h3><p>Self-reports are not confirmed diagnoses. Clinical status and doctor verification are separate.</p>
    {user.role==='doctor' && <SelectField label="Verification filter" name="verification_filter" value={filter} values={['','pending_review','needs_clarification','confirmed','rejected']} onChange={e=>{if(allowClinicalNavigation()){setFilter(e.target.value);setOffset(0);setSelected(null);}}}/>}
    <DiagnosisCreate key={read.revision} patientId={patientId} token={token} user={user} refresh={refresh}/>
    {can(user.role, 'conditionReport') && <details><summary>Report a condition</summary><CommandForm token={token} path={path} build={conditionPayload} onSaved={refresh} label="Submit self-report"><Field label="Condition name" name="name" required maxLength={200} /><Field label="Reported onset date (optional)" name="reported_onset_date" type="date" /><label>Description<textarea name="description" maxLength={4000} /></label><label>Relevant medical history<textarea name="medical_history" maxLength={4000} /></label></CommandForm></details>}
    <ReadState resource={read} title="Conditions">{rows => <>{!rows.length && <p>No structured conditions recorded. This does not establish an absence of medical conditions.</p>}{rows.map(row => <article className="clinical-card" key={row.condition_id}><h4>{row.name}</h4><strong>{conditionLabel(row)}</strong><p>Source: {readable(row.source)}</p><p>Clinical status: {readable(row.clinical_status)} - Version {row.version}</p><p>{row.description}</p><p>{row.medical_history}</p><p>Reported onset: {row.reported_onset_date || 'Not recorded'} - Updated {formatDate(row.updated_at)}</p>{row.last_review && <p>Last review: {readable(row.last_review.action)} - {row.last_review.reason} - {formatDate(row.last_review.recorded_at)}</p>}
    {can(user.role, 'conditionReport') && row.source === 'patient_self_report' && row.verification_status === 'needs_clarification' && <CommandForm key={row.version} token={token} path={path + '/' + encodeURIComponent(row.condition_id) + '/clarifications'} build={f => ({ expected_version: row.version, response: f.response.trim() })} onSaved={refresh} label="Send clarification"><label>Your clarification<textarea name="response" required maxLength={4000} /></label></CommandForm>}
    <DoctorReview key={row.version} row={row} path={path+'/'+encodeURIComponent(row.condition_id)} token={token} user={user} refresh={refresh}/>
    <button className="secondary" onClick={() => allowClinicalNavigation() && setSelected(selected === row.condition_id ? null : row.condition_id)}>Review history for {row.name}</button>{selected === row.condition_id && <RecordHistory path={path + '/' + encodeURIComponent(row.condition_id) + '/history'} token={token} />}</article>)}<PageControls offset={offset} setOffset={v=>allowClinicalNavigation()&&setOffset(v)} count={rows.length} /></>}</ReadState>
  </section>;
}
function Notes({ patientId, token, user }) {
  const [offset, setOffset] = useState(0), [selected, setSelected] = useState(null);
  const path = patientPath(patientId, 'clinical-notes');
  const read = useClinicalRead(path + `?offset=${offset}&limit=20`, token);
  const refresh=()=>{setSelected(null);read.retry();};
  return <section className="panel"><h3>Clinical notes shared with you</h3><DoctorNote key={read.revision} patientId={patientId} token={token} user={user} refresh={refresh}/><ReadState resource={read} title="Clinical notes">{rows => <>{!rows.length && <p>No authorized clinical notes recorded.</p>}{rows.map(row => <article className="clinical-card" key={row.note_id}><h4>{readable(row.category)}</h4><p>{row.text}</p><p>Author: {row.reported_by} - {formatDate(row.created_at)} - Updated {formatDate(row.updated_at)} - Version {row.version}</p><p>Visibility: {readable(row.visibility)}</p><DoctorNote key={row.version} row={row} patientId={patientId} token={token} user={user} refresh={refresh}/><button className="secondary" onClick={() => allowClinicalNavigation() && setSelected(selected === row.note_id ? null : row.note_id)}>Amendment history</button>{selected === row.note_id && <RecordHistory path={path + '/' + encodeURIComponent(row.note_id) + '/history'} token={token} note />}</article>)}<PageControls offset={offset} setOffset={v=>allowClinicalNavigation()&&setOffset(v)} count={rows.length} /></>}</ReadState></section>;
}
export default function ClinicalRecords(props) { return <div className="clinical-stack"><Conditions {...props} /><Notes {...props} /></div>; }
