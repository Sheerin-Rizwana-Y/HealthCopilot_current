// Presentation helpers only: no clinical thresholds or scheduling rules.
export const recordedNumber = value => typeof value === 'number' && Number.isFinite(value);
export function recordedPoints(rows, field, timeField = 'recorded_at') {
  return rows.filter(row => recordedNumber(row[field]) && Number.isFinite(Date.parse(row[timeField])))
    .map(row => ({ value: row[field], at: row[timeField] })).sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
}
export function recordedRange(points) {
  return points.length ? { minimum: Math.min(...points.map(p => p.value)), maximum: Math.max(...points.map(p => p.value)) } : null;
}
export function plotPoints(points) {
  const range = recordedRange(points);
  if (!range) return [];
  const start = Date.parse(points[0].at), end = Date.parse(points.at(-1).at);
  return points.map(point => ({ ...point,
    x: end === start ? 160 : 12 + 296 * (Date.parse(point.at) - start) / (end - start),
    y: range.maximum === range.minimum ? 55 : 98 - 86 * (point.value - range.minimum) / (range.maximum - range.minimum),
  }));
}
export const readable = value => value == null || value === '' ? 'Not recorded' : String(value).replaceAll('_', ' ');
export function reportedScore(observation) {
  return (observation.reported_fields ? observation.reported_fields.includes('pain_score') : observation.kind === 'created') && recordedNumber(observation.pain_score) ? observation.pain_score : null;
}
export function patientPath(patientId, suffix) {
  return '/patients/' + encodeURIComponent(patientId) + '/' + suffix;
}

export const hasPainSummary = episode => episode.category === 'pain' && ['prolonged', 'recurring'].includes(episode.occurrence_pattern);
