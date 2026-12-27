import { allowClinicalNavigation } from './clinicalCommands.js';
import { useState } from 'react';
import { formatDate } from './api.js';
import { patientPath, readable, recordedPoints, reportedScore, hasPainSummary } from './clinicalRead.js';
import { useClinicalRead, ReadState, PageControls, Trend } from './ClinicalRead.jsx';

function EpisodeDetails({ episode, patientId, token }) {
  const [offset, setOffset] = useState(0);
  const observations = useClinicalRead(patientPath(patientId, `symptom-episodes/${encodeURIComponent(episode.episode_id)}/observations?offset=${offset}&limit=20`), token);
  const pain = useClinicalRead(hasPainSummary(episode) ? patientPath(patientId, `pain-summaries/${encodeURIComponent(episode.episode_id)}?days=30`) : null, token);
  return <div className="clinical-detail"><h4>{episode.name}: recorded details</h4>
    <p>Onset: {formatDate(episode.onset_at)} · Onset precision: {readable(episode.onset_precision)} · Resolved: {formatDate(episode.resolved_at)}</p>
    <p>{episode.description || 'No description recorded.'}</p><p>{episode.notes || 'No notes recorded.'}</p>
    <dl>{['pain_characteristics', 'pain_triggers', 'relieving_factors', 'pain_pattern', 'mobility_impact', 'sleep_impact', 'daily_activity_impact', 'previous_episode_id'].map(field => <div key={field}><dt>{readable(field)}</dt><dd>{Array.isArray(episode[field]) ? episode[field].map(readable).join(', ') || 'Not recorded' : readable(episode[field])}</dd></div>)}</dl>
    <h4>Observation history</h4><ReadState resource={observations} title="Observations">{rows => <>{!rows.length && <p>No observations in this page. Absence of observations does not mean recovery.</p>}{rows.map(row => <article className="clinical-card" key={row.observation_id}><strong>{readable(row.kind)} · version {row.version}</strong><p>{formatDate(row.recorded_at)} · {readable(row.reporter_role)}</p><p>Status: {readable(row.status)} · Severity: {readable(row.severity)}</p><p>Newly reported pain score: {reportedScore(row) ?? 'Not recorded'}</p><p>{row.notes || 'No notes recorded.'}</p>{['pain_characteristics','pain_triggers','relieving_factors','pain_pattern','mobility_impact','sleep_impact','daily_activity_impact'].filter(field => row.reported_fields?.includes(field)).map(field => <p key={field}>{readable(field)}: {readable(row[field])}</p>)}<small>Reported fields: {row.reported_fields?.map(readable).join(', ') || 'Not specified'}. Other snapshot fields may carry earlier information.</small></article>)}<PageControls offset={offset} setOffset={value => { if (allowClinicalNavigation()) setOffset(value); }} count={rows.length} /></>}</ReadState>
    {hasPainSummary(episode) && <><h4>Pain summary: last 30 days</h4><ReadState resource={pain} title="Pain summary">{summary => <><p>Calculated from reported observations; no inferred recovery or interpolated scores.</p><p>Reported scores: {summary.score_count ?? 'Unavailable'} · Latest score: {summary.latest_score ?? 'Not recorded'} · Latest score at: {formatDate(summary.latest_score_at)}</p><Trend title="Reported pain scores" points={recordedPoints(summary.score_history || [], 'pain_score')} unit="/10" /></>}</ReadState></>}
  </div>;
}
export default function SymptomsRead({ patientId, token, renderActions }) {
  const [status, setStatus] = useState('all');
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState(null);
  const resource = useClinicalRead(patientPath(patientId, `symptom-episodes?status=${status}&offset=${offset}&limit=20`), token);
  return <section className="panel clinical-symptoms"><h3>Symptoms and chronic pain</h3><p>Caregiver-managed observations retain their reported history. Prolonged pain does not require daily reporting; missing observations do not imply recovery.</p>
    <label>Episode status<select value={status} onChange={event => { if (!allowClinicalNavigation()) return; setStatus(event.target.value); setOffset(0); setSelected(null); }}>{['all', 'active', 'improving', 'worsening', 'resolved', 'ongoing'].map(value => <option key={value}>{value}</option>)}</select></label>
    <ReadState resource={resource} title="Symptom episodes">{rows => <>{!rows.length && <p>No symptom episodes recorded for this filter. This does not establish an absence of symptoms.</p>}<div className="clinical-grid">{rows.map(episode => <article className="clinical-card" key={episode.episode_id}><h4>{episode.name}</h4><p>{readable(episode.category)} · {readable(episode.body_location)} · {readable(episode.side)}</p><p>{readable(episode.status)} · {readable(episode.severity)} · {readable(episode.occurrence_pattern)}</p><p>Pain score in current record: {episode.pain_score ?? 'Not recorded'}</p><p>Updated {formatDate(episode.updated_at)} · {readable(episode.verification_status)}</p><button className="secondary" aria-expanded={selected?.episode_id === episode.episode_id} onClick={() => allowClinicalNavigation() && setSelected(selected?.episode_id === episode.episode_id ? null : episode)}>View {episode.name} history</button></article>)}</div><PageControls offset={offset} setOffset={value => { if (!allowClinicalNavigation()) return; setOffset(value); setSelected(null); }} count={rows.length} /></>}</ReadState>
    {selected && resource.state === 'ready' && <div key={selected.episode_id}><EpisodeDetails episode={selected} patientId={patientId} token={token} />{renderActions?.(selected)}</div>}
  </section>;
}
