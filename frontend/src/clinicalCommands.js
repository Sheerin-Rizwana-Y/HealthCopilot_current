// Exact public command payloads. Actor, verification and patient scope are server owned.
export function conditionPayload(form) {
  return { name: form.name.trim(), description: form.description || '', reported_onset_date: form.reported_onset_date || null, medical_history: form.medical_history || '' };
}
export function medicationPayload(form) {
  const kind = form.schedule_kind;
  return { name: form.name.trim(), generic_name: form.generic_name || null, form: form.form.trim(),
    strength: form.strength === '' ? null : Number(form.strength), strength_unit: form.strength_unit || null,
    dose: Number(form.dose), dose_unit: form.dose_unit.trim(), route: form.route.trim(),
    schedule: { kind, timezone: form.timezone, times: kind === 'as_needed' ? [] : form.times.split(',').map(v => v.trim()).filter(Boolean),
      weekdays: ['weekly','weekdays'].includes(kind) ? (form.weekdays || '').split(',').filter(v=>v.trim() !== '').map(Number) : [],
      interval_days: kind === 'interval' ? Number(form.interval_days) : null },
    start_date: form.start_date, end_date: form.end_date || null, purpose: form.purpose || '', instructions: form.instructions || '', condition_id: form.condition_id || null };
}
export function createCommand(path, body, key = crypto.randomUUID(), method = 'POST') {
  return Object.freeze({ path, serialized: JSON.stringify(body), key, method });
}
export function commandOptions(command, token, signal) {
  return { token, signal, method: command.method || 'POST', body: JSON.parse(command.serialized), headers: { 'Idempotency-Key': command.key } };
}
export const canEditPersonal = (row, permitted) => permitted && row.category === 'self_reported' && row.status === 'active';
export const conditionLabel = row => row.verification_status === 'confirmed' ? (row.last_review?.action === 'correct' ? 'Doctor-confirmed (corrected)' : 'Doctor-confirmed diagnosis') : ({ pending_review: 'Self-reported - pending review', needs_clarification: 'Needs clarification', rejected: 'Rejected by doctor' }[row.verification_status] || 'Legacy unverified');
export const adherenceLabel = state => ({ taken: 'Taken', missed: 'Missed', skipped: 'Skipped', refused: 'Refused', not_recorded: 'Not recorded' }[state] || 'Unknown');
export function localAIRequest(form) { return { question: form.question.trim(), topics: form.topic ? [form.topic] : [], days: Number(form.days), mode: 'local' }; }

// Navigation never silently discards an unresolved clinical command.
export function allowClinicalNavigation() {
  const detail = { dirty: false, pending: false };
  window.dispatchEvent(new CustomEvent('lifora-before-clinical-navigation', {detail}));
  if (detail.pending) { window.dispatchEvent(new Event('lifora-clinical-navigation-blocked')); return false; }
  return !detail.dirty || window.confirm('Leave this form and discard its unsaved entries?');
}
