// Exact PR12/13 commands; patient and actor are owned by the server.
const text = v => (v || '').trim();
const instant = v => { if (!v || !Number.isFinite(new Date(v).getTime())) throw Error('Enter a valid time'); return new Date(v).toISOString(); };
const version = v => { if (!Number.isInteger(v) || v < 1) throw Error('Refresh the record'); return v; };
export function painPayload(f) {
  const body = {};
  for (const key of ['pain_characteristics', 'pain_triggers', 'relieving_factors', 'mobility_impact', 'sleep_impact', 'daily_activity_impact'])
    if (text(f[key])) body[key] = text(f[key]);
  if (f.pain_pattern) { if (!['continuous','intermittent'].includes(f.pain_pattern)) throw Error('Invalid pain pattern'); body.pain_pattern = f.pain_pattern; }
  if (f.pain_score != null && text(String(f.pain_score)) !== '') {
    const score = Number(f.pain_score);
    if (!Number.isInteger(score) || score < 0 || score > 10) throw Error('Invalid pain score');
    body.pain_score = score;
  }
  return body;
}
export function episodePayload(f, previousEpisodes = []) {
  const body = { name: text(f.name), category: f.category, body_location: text(f.body_location), side: f.side,
    onset_at: instant(f.onset_at), severity: f.severity, occurrence_pattern: f.occurrence_pattern,
    description: text(f.description), notes: text(f.notes), ...painPayload(f) };
  if (f.previous_episode_id) {
    const previous = previousEpisodes.find(row => row.episode_id === f.previous_episode_id && row.status === 'resolved');
    if (!previous || new Date(body.onset_at) < new Date(previous.resolved_at)) throw Error('Recurrence must follow a resolved episode');
    body.previous_episode_id = previous.episode_id;
    body.occurrence_pattern = 'recurring';
  }
  return body;
}
export function observationPayload(f, episode) {
  if (episode.status === 'resolved') throw Error('Resolved episodes are terminal');
  const body = { expected_version: version(episode.version), notes: text(f.notes), ...painPayload(f) };
  if (f.status) { if (!['active','improving','worsening'].includes(f.status)) throw Error('Invalid status'); body.status = f.status; }
  if (f.severity) { if (!['mild','moderate','severe'].includes(f.severity)) throw Error('Invalid severity'); body.severity = f.severity; }
  if (!body.notes && Object.keys(body).length === 2) throw Error('Enter an observation');
  return body;
}
export function resolutionPayload(f, episode) {
  if (episode.status === 'resolved' || !text(f.notes)) throw Error('Resolution notes required');
  return { expected_version: version(episode.version), notes: text(f.notes), ...(f.resolved_at ? { resolved_at: instant(f.resolved_at) } : {}) };
}

export function measurementPayload(f, config) {
  if (config.status !== 'active' || config.configuration.category !== 'periodic_measurement') throw Error('Select an active periodic configuration snapshot');
  const values = {};
  for (const component of config.configuration.components) {
    const raw = f['value_' + component.identifier];
    if (raw == null || String(raw).trim() === '' || !Number.isFinite(Number(raw))) throw Error('Each configured component requires a finite value');
    values[component.identifier] = { value: Number(raw), unit: component.unit };
  }
  return { configuration_id: config.configuration_id, configuration_version: version(config.version), values,
    measured_at: instant(f.measured_at), source: config.configuration.source, notes: text(f.notes) };
}

export function adherencePayload(f, occurrence, correction = false) {
  if (!['taken','missed','skipped','refused'].includes(f.status)) throw Error('Choose an outcome');
  if ((correction || f.status === 'skipped') && !text(f.reason)) throw Error('A reason is required');
  if (!occurrence.scheduled_at && f.status !== 'taken') throw Error('PRN supports Taken only');
  const body = {status:f.status,reason:text(f.reason),notes:text(f.notes)};
  if (f.status === 'taken') body.actual_at = instant(f.actual_at);
  if (correction) {
    body.expected_version = version(occurrence.version);
    if (!occurrence.scheduled_at && new Date(body.actual_at).getTime() !== new Date(occurrence.actual_at).getTime()) throw Error('PRN administration time cannot be changed');
  } else {
    if (!/^[a-f0-9]{64}$/.test(occurrence.occurrence_id) || occurrence.adherence_id || occurrence.due === false) throw Error('Select an unrecorded due occurrence');
    Object.assign(body,{medication_version:version(occurrence.medication_version),occurrence_id:occurrence.occurrence_id,scheduled_at:occurrence.scheduled_at ?? null,expected_version:0});
  }
  return body;
}
// Owner-approved interoperability with medication_schedule.identity; no scheduling logic.
export async function prnPayload(f, medication) {
  if (medication.schedule?.kind !== 'as_needed' || medication.status !== 'active') throw Error('Select an active PRN record');
  const actual = instant(f.actual_at);
  const pythonInstant = actual.endsWith('.000Z') ? actual.replace('.000Z','+00:00') : actual.replace(/\.(\d{3})Z$/, '.$1000+00:00');
  const values = [medication.medication_id,version(medication.version),pythonInstant,'prn'];
  const serialized = '[' + values.map(v => JSON.stringify(v)).join(', ') + ']';
  const digest = await crypto.subtle.digest('SHA-256',new TextEncoder().encode(serialized));
  const occurrence_id = Array.from(new Uint8Array(digest),n=>n.toString(16).padStart(2,'0')).join('');
  return adherencePayload({...f,status:'taken'}, {occurrence_id,medication_version:medication.version,scheduled_at:null});
}
