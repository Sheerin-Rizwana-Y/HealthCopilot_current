import { allowClinicalNavigation } from './clinicalCommands.js';
import { useState } from 'react';
import { CommandForm, Field } from './ClinicalCommands.jsx';
import { useClinicalRead, ReadState, PageControls } from './ClinicalRead.jsx';
import SymptomsRead from './SymptomsRead.jsx';
import { patientPath, readable } from './clinicalRead.js';
import { episodePayload, observationPayload, resolutionPayload } from './caregiver.js';

export const Choice = ({ label, name, options, optional = false }) => <label>{label}<select name={name}>{optional && <option value="">Not reported / unchanged</option>}{options.map(v => <option key={v} value={v}>{readable(v)}</option>)}</select></label>;
function PainFields() {
  return <><Field label="Pain score 0-10 (only if newly reported)" name="pain_score" type="number" min="0" max="10" step="1" />
    <Choice label="Pain pattern" name="pain_pattern" options={['continuous','intermittent']} optional />
    {[['pain_characteristics','Pain characteristics',500],['pain_triggers','Pain triggers',1000],['relieving_factors','Relieving factors',1000],['mobility_impact','Effect on mobility',500],['sleep_impact','Effect on sleep',500],['daily_activity_impact','Effect on daily activity',1000]].map(([name,label,max]) => <Field key={name} label={label} name={name} maxLength={max} />)}</>;
}
function NewEpisode({ patientId, token, refresh }) {
  const [offset, setOffset] = useState(0);
  const previous = useClinicalRead(patientPath(patientId, `symptom-episodes?status=resolved&offset=${offset}&limit=20`), token);
  return <details className="panel"><summary>Report a symptom or pain</summary><p>Record observations, not a diagnosis. Say who reported the symptom in the notes. Recurrence creates a new episode linked to a resolved episode.</p>
    <ReadState resource={previous} title="Eligible previous episodes">{episodes => <><PageControls offset={offset} setOffset={value => { if (allowClinicalNavigation()) setOffset(value); }} count={episodes.length} />
      <CommandForm token={token} path={patientPath(patientId, 'symptom-episodes')} build={f => episodePayload(f, episodes)} onSaved={refresh} label="Save report">
        <div className="clinical-form-grid"><Choice label="Category" name="category" options={['pain','fever','cough','cold','seasonal_illness','general_discomfort','other']} />
        <Field label="Name (including other symptoms)" name="name" required maxLength={100} />
        <Field label="Body location" name="body_location" maxLength={100} />
        <Choice label="Side" name="side" options={['not_applicable','left','right','both']} />
        <Choice label="Severity" name="severity" options={['mild','moderate','severe']} />
        <Choice label="Occurrence pattern" name="occurrence_pattern" options={['temporary','recurring','prolonged']} />
        <Field label="Started" name="onset_at" type="datetime-local" required />
        <label>Previous resolved episode (optional)<select name="previous_episode_id" defaultValue=""><option value="">New unlinked episode</option>{episodes.filter(e => e.status === 'resolved').map(e => <option key={e.episode_id} value={e.episode_id}>{e.name} - resolved {e.resolved_at}</option>)}</select></label>
        <PainFields /><Field label="Description" name="description" maxLength={2000} /><Field label="Notes" name="notes" maxLength={2000} /></div>
      </CommandForm></>}</ReadState></details>;
}
function EpisodeActions({ episode, patientId, token, refresh }) {
  if (episode.status === 'resolved') return <p>This episode is resolved. Use Report a symptom or pain to record a linked recurrence.</p>;
  const path = patientPath(patientId, 'symptom-episodes/' + encodeURIComponent(episode.episode_id));
  return <><details><summary>Record an observation</summary><p>Blank fields are not reported. Previous scores are never filled in automatically.</p>
    <CommandForm token={token} path={path + '/observations'} build={f => observationPayload(f, episode)} onSaved={refresh} label="Save observation"><div className="clinical-form-grid">
      <Choice label="Observed status" name="status" options={['active','improving','worsening']} optional />
      <Choice label="Observed severity" name="severity" options={['mild','moderate','severe']} optional />
      <PainFields /><Field label="Observation notes" name="notes" maxLength={2000} /></div></CommandForm></details>
    <details><summary>Resolve episode</summary><CommandForm token={token} path={path + '/resolve'} build={f => resolutionPayload(f, episode)} onSaved={refresh} label="Confirm resolution"><Field label="Resolution notes" name="notes" required maxLength={2000} /><Field label="Resolved at (blank uses server time)" name="resolved_at" type="datetime-local" /></CommandForm></details></>;
}
export default function CaregiverSymptoms({ patientId, token, user }) {
  const [revision, setRevision] = useState(0);
  if (user?.role !== 'caregiver') return null;
  const refresh = () => setRevision(n => n + 1);
  return <div key={revision}><NewEpisode patientId={patientId} token={token} refresh={refresh} /><SymptomsRead patientId={patientId} token={token} renderActions={episode => <EpisodeActions episode={episode} patientId={patientId} token={token} refresh={refresh} />} /></div>;
}
