const care = ['patient', 'caregiver', 'family_member', 'doctor'];
const grants = {
  conditionReport: ['patient'], personalMedication: ['patient', 'family_member'], notifications: care,
  medical: care, reports: care, reportWrite: care,
  reading: ['caregiver', 'doctor'], symptom: ['patient', 'caregiver', 'doctor'],
  history: ['patient', 'caregiver', 'doctor'], diagnosis: ['doctor'],
  medication: ['patient', 'family_member', 'doctor'], adherence: ['caregiver'],
  contacts: ['patient'], respond: care, acknowledge: ['caregiver', 'family_member', 'doctor'],
  resolve: ['caregiver'], alertAcknowledge: ['caregiver', 'doctor'],
  users: ['admin'], system: ['admin', 'technician'],
  self: [...care, 'admin', 'technician'], selectPatient: ['caregiver', 'family_member', 'doctor'],
};
export function can(role, permission) { return grants[permission]?.includes(role) ?? false; }
export function canOpenTab(role, tab) {
  if (tab === 'ai') return ['caregiver', 'family_member', 'doctor'].includes(role);
  const permission = { overview: 'medical', symptoms: 'medical', reports: 'reports', history: 'medical',
    emergency: 'medical', users: 'users', security: 'self', system: 'system' }[tab];
  return can(role, permission);
}
