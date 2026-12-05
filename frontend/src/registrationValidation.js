const validEmail = (value) => /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(value.trim());
export const validPhone = (value) => /^\+[1-9][0-9]{7,14}$/.test(value.trim().replace(/[ ()-]/g, ''));

export function validateRegistration({ fullName, email, phone, password, confirmPassword, linkedContacts }) {
  if (fullName.trim().length < 2) return 'Enter the patient’s full name.';
  if (!validEmail(email)) return 'Enter a valid patient email address.';
  if (!validPhone(phone)) return 'Enter the patient phone number with country code (e.g. +91…).';
  if (password !== confirmPassword) return 'The passwords do not match.';
  if (password.length < 10 || password.length > 128 || !/\p{L}/u.test(password) || !/\p{Nd}/u.test(password)) return 'Use 10–128 password characters including a letter and a number.';
  const emails = new Set([email.trim().toLowerCase()]);
  for (const contact of linkedContacts) {
    const label = contact.role.replaceAll('_', ' ');
    if (contact.full_name.trim().length < 2) return `Enter the ${label} full name.`;
    if (!validEmail(contact.email)) return `Enter a valid ${label} email address.`;
    if (!validPhone(contact.phone)) return `Enter the ${label} phone number with country code.`;
    const normalized = contact.email.trim().toLowerCase();
    if (emails.has(normalized)) return 'Each account must use a different email address.';
    emails.add(normalized);
  }
  return '';
}
