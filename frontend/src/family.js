// Adapted from PR #20 (Sarath): shared family sections; backend authorizes records.
const FAMILY = ['readings', 'symptoms', 'monitoring', 'records', 'medications', 'alerts', 'ai'];
export const visibleSections = (role, sections) =>
  role === 'family_member' ? sections.filter(([id]) => FAMILY.includes(id)) : sections;
