import test from 'node:test';
import assert from 'node:assert/strict';
import { validateProfile, validatePassword } from '../src/profileValidation.js';
const profile = { full_name: 'Synthetic User', phone: '+919876543210', date_of_birth: '1960-06-15', address: '' };
test('valid profile and optional fields', () => {
  assert.equal(validateProfile(profile), '');
  assert.equal(validateProfile({ ...profile, date_of_birth: '' }), '');
  assert.equal(validateProfile({ ...profile, phone: '+91 98765-43210' }), '');
});
test('reject missing or domestic phone and blank names', () => {
  for (const phone of ['', '9876543210', '+0123456789']) assert.ok(validateProfile({ ...profile, phone }));
  assert.ok(validateProfile({ ...profile, full_name: ' ' }));
});
test('reject impossible and future dates, accept leap day', () => {
  for (const date_of_birth of ['2025-02-29', '2026-12-06', '1899-01-01', 'bad']) assert.ok(validateProfile({ ...profile, date_of_birth }, '2026-12-05'));
  assert.equal(validateProfile({ ...profile, date_of_birth: '2000-02-29' }), '');
});
test('password rules and confirmation', () => {
  assert.equal(validatePassword('OldPassword123', 'NewPassword456', 'NewPassword456'), '');
  assert.ok(validatePassword('OldPassword123', 'NewPassword456', 'Mismatch123'));
  assert.ok(validatePassword('OldPassword123', 'onlyletters', 'onlyletters'));
  assert.ok(validatePassword('OldPassword123', 'OldPassword123', 'OldPassword123'));
});
