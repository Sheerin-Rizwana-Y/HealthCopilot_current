// UI filtering only; the backend remains authoritative for access.
const FAMILY = ['readings', 'symptoms', 'monitoring', 'medications', 'alerts'];
export const visibleSections = (role, sections) =>
  role === 'family_member' ? sections.filter(([id]) => FAMILY.includes(id)) : sections;
