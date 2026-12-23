const roles = { caregiver: 'caregiver', family_member: 'family member', doctor: 'doctor' };
const fields = { phone: 'phone number', email: 'email address', full_name: 'full name', password: 'password' };

// Consume the existing API client's flattened messages without changing its contract.
// Resolve indexes against the exact request snapshot, never the visible form order.
export function authFieldErrors(message, submittedContacts = [], account = 'patient') {
  return String(message).split('; ').map((text) => {
    const match = /^(?:linked_contacts\.(\d+)\.)?(phone|email|full_name|password): (.+)$/.exec(text);
    if (!match) return { field: null, message: text };
    const [, index, name, detail] = match;
    const role = index === undefined ? account : submittedContacts[Number(index)]?.role;
    const label = index === undefined ? (account === 'invitation' ? 'your' : 'patient') : roles[role];
    if (!label) return { field: null, message: text };
    const phoneHint = name === 'phone' && /^(?:Invalid phone number|Phone is required|Field required)$/i.test(detail);
    return {
      field: `${role}.${name}`,
      message: phoneHint ? `Enter a valid ${label === 'your' ? 'phone number' : label + ' phone number'} with country code.`
        : `${label === 'your' ? 'Your' : label[0].toUpperCase() + label.slice(1)} ${fields[name]}: ${detail}`,
    };
  });
}

export function localPhoneErrorField(message, contacts = [], account = 'patient') {
  if (message.startsWith('Enter the patient phone number')) return 'patient.phone';
  if (account === 'invitation' && message === 'Enter your phone number with country code.') return 'invitation.phone';
  const contact = contacts.find(({ role }) => message === `Enter the ${role.replaceAll('_', ' ')} phone number with country code.`);
  return contact ? `${contact.role}.phone` : null;
}
export const clearEditedField = (errors, field) => errors.filter((error) => error.field !== field);
