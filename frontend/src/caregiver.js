// Public EpisodeCreate payload. Actor and patient scope are server owned.
export function episodePayload(f) {
  const body = { name: f.name.trim(), category: f.category, body_location: f.body_location.trim(), side: f.side,
    onset_at: new Date(f.onset_at).toISOString(), severity: f.severity, occurrence_pattern: f.occurrence_pattern,
    notes: f.notes.trim() };
  for (const key of ['pain_characteristics', 'mobility_impact', 'sleep_impact', 'daily_activity_impact'])
    if (f[key]?.trim()) body[key] = f[key].trim();
  if (f.pain_score !== '' && f.pain_score != null) body.pain_score = Number(f.pain_score);
  return body;
}
