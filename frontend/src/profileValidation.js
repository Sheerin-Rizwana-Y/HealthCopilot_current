import { validPhone } from './registrationValidation.js';

export function validateProfile(value, today = new Date().toISOString().slice(0, 10)) {
  if (value.full_name.trim().length < 2 || value.full_name.trim().length > 120) return 'Enter a full name of 2-120 characters.';
  if (!validPhone(value.phone)) return 'Enter a phone number with country code (for example +919876543210).';
  if (value.date_of_birth) {
    const parsed = new Date(`${value.date_of_birth}T00:00:00Z`);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(value.date_of_birth) || Number.isNaN(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== value.date_of_birth || value.date_of_birth < '1900-01-01' || value.date_of_birth > today) return 'Enter a valid date of birth between 1900-01-01 and today.';
  }
  if (value.address.length > 500) return 'Address must be at most 500 characters.';
  if ((value.hospital_clinic || '').length > 200) return 'Hospital or clinic must be at most 200 characters.';
  return '';
}

export function validatePassword(current, next, confirmation) {
  if (!current) return 'Enter your current password.';
  if (next !== confirmation) return 'The new passwords do not match.';
  if (current === next) return 'Choose a different new password.';
  if (next.length < 10 || next.length > 128 || !/\p{L}/u.test(next) || !/\p{Nd}/u.test(next)) return 'Use 10-128 characters including a letter and a number.';
  return '';
}
