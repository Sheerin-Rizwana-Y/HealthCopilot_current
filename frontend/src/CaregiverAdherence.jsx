import { useState } from 'react';
import { CommandForm, Field } from './ClinicalCommands.jsx';
import { RecordHistory } from './ClinicalRecords.jsx';
import { adherencePayload, prnPayload } from './caregiver.js';

function OutcomeFields({ correction = false, prn = false, actualAt }) {
  const [status, setStatus] = useState(prn ? 'taken' : '');
  return <div className="clinical-form-grid"><label>Observed medication outcome<select name="status" value={status} onChange={e => setStatus(e.target.value)} required>{!prn && <option value="">Select an observed outcome</option>}{(prn ? ['taken'] : ['taken','missed','skipped','refused']).map(v => <option key={v} value={v}>{v[0].toUpperCase() + v.slice(1)}</option>)}</select></label>
    {status === 'taken' && (prn && actualAt ? <><p>PRN time is fixed: {actualAt}</p><input type="hidden" name="actual_at" value={actualAt} readOnly /></> : <Field label="Actual administration time" name="actual_at" type="datetime-local" required />)}
    <Field label={correction ? 'Correction reason' : 'Reason (required for Skipped)'} name="reason" required={correction || status === 'skipped'} maxLength={2000} /><Field label="Adherence notes" name="notes" maxLength={2000} /></div>;
}
export function CaregiverAdherence({ item, kind, path, token, user, refresh }) {
  if (user?.role !== 'caregiver') return null;
  const correction = kind === 'adherence';
  if (!correction && (item.adherence_id || !item.due)) return <p>{item.adherence_id ? 'Open Recorded adherence to review or correct this outcome.' : 'This occurrence is not yet due.'}</p>;
  const target = correction ? path + '/adherence/' + encodeURIComponent(item.adherence_id) + '/corrections' : path + '/adherence';
  return <><details><summary>{correction ? 'Correct adherence record' : 'Record adherence'}</summary>
    <CommandForm key={item.version || item.occurrence_id} token={token} path={target} build={f => adherencePayload(f,item,correction)} onSaved={refresh} label={correction ? 'Save adherence correction' : 'Save adherence'}><OutcomeFields correction={correction} prn={!item.scheduled_at} actualAt={correction ? item.actual_at : null} /></CommandForm></details>
    {correction && <details><summary>Original and corrected adherence history</summary><RecordHistory path={path + '/adherence/' + encodeURIComponent(item.adherence_id) + '/history'} token={token} /></details>}</>;
}
export function PRNAdministration({ row, path, token, user, refresh }) {
  if (user?.role !== 'caregiver' || row.schedule?.kind !== 'as_needed' || row.status !== 'active') return null;
  return <details><summary>Record PRN administration</summary><p>Record an actual administration only. PRN has no scheduled missed doses. The server validates course dates and medication version.</p><CommandForm key={row.version} token={token} path={path + '/adherence'} build={f => prnPayload(f,row)} onSaved={refresh} label="Record PRN Taken"><OutcomeFields prn /></CommandForm></details>;
}
