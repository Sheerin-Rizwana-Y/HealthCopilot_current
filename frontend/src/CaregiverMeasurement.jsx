import { allowClinicalNavigation } from './clinicalCommands.js';
import { useState } from 'react';
import { CommandForm, Field } from './ClinicalCommands.jsx';
import { useClinicalRead, ReadState, PageControls } from './ClinicalRead.jsx';
import { patientPath, readable } from './clinicalRead.js';
import { measurementPayload } from './caregiver.js';

export default function CaregiverMeasurement({ config, patientId, token, refresh, user }) {
  const [offset, setOffset] = useState(0), [selected, setSelected] = useState('');
  const history = useClinicalRead(patientPath(patientId, `monitoring-configurations/${encodeURIComponent(config.configuration_id)}/history?offset=${offset}&limit=20`), token);
  if (user?.role !== 'caregiver') return null;
  return <details><summary>Record a measurement</summary><p>Select the actual configuration version for the measurement time. The server validates applicability; schedules are never calculated here.</p>
    <ReadState resource={history} title="Configuration versions">{events => {
      const versions = [config, ...events.map(e => e.snapshot)].filter((v,i,all) => v && v.status === 'active' && v.configuration.category === 'periodic_measurement' && all.findIndex(other => other?.version === v.version) === i);
      const snapshot = versions.find(v => String(v.version) === selected) || versions[0];
      return <><label>Configuration version<select value={snapshot?.version || ''} onChange={e => { if (allowClinicalNavigation()) setSelected(e.target.value); }}>{versions.map(v => <option key={v.version} value={v.version}>Version {v.version} - {v.configuration.parameter_name} - effective {v.configuration.effective_date}</option>)}</select></label><PageControls offset={offset} setOffset={value => { if (allowClinicalNavigation()) setOffset(value); }} count={events.length} />
      {snapshot ? <CommandForm key={snapshot.version} token={token} path={patientPath(patientId, 'periodic-measurements')} build={f => measurementPayload(f, snapshot)} onSaved={refresh} label="Record measurement"><p>Configured source: {readable(snapshot.configuration.source)}. Enter only measurements from this source.</p><div className="clinical-form-grid">{snapshot.configuration.components.map(c => <Field key={c.identifier} label={`${c.name} (${c.unit})`} name={'value_' + c.identifier} type="number" step="any" required />)}<Field label="Measured at" name="measured_at" type="datetime-local" required /><Field label="Measurement notes" name="notes" maxLength={2000} /></div></CommandForm> : <p>No active periodic version is available on this page.</p>}</>;
    }}</ReadState></details>;
}
