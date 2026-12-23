import test from 'node:test';
import assert from 'node:assert/strict';
import { authFieldErrors, localPhoneErrorField, clearEditedField } from '../src/authErrors.js';

test('contact indexes follow the submitted order including omitted sections', () => {
  for (const contacts of [[{ role: 'doctor' }], [{ role: 'family_member' }, { role: 'doctor' }], [{ role: 'doctor' }, { role: 'caregiver' }]]) {
    contacts.forEach((contact, index) => {
      const [error] = authFieldErrors(`linked_contacts.${index}.phone: Invalid phone number`, contacts);
      assert.equal(error.field, `${contact.role}.phone`);
      assert.equal(error.message, `Enter a valid ${contact.role.replaceAll('_', ' ')} phone number with country code.`);
    });
  }
});
test('known paths retain unusual backend details and unknown paths remain intact', () => {
  const errors = authFieldErrors('linked_contacts.0.phone: Service verification unavailable; future.value: Check supporting details; linked_contacts.9.phone: Invalid phone number', [{role:'doctor'}]);
  assert.equal(errors[0].message, 'Doctor phone number: Service verification unavailable');
  assert.deepEqual(errors.slice(1), [
    { field:null, message:'future.value: Check supporting details' },
    { field:null, message:'linked_contacts.9.phone: Invalid phone number' },
  ]);
});
test('editing one phone removes only its issue, without a success message', () => {
  const errors = authFieldErrors('linked_contacts.0.phone: Invalid phone number; linked_contacts.1.email: Invalid email; Account unavailable', [{role:'caregiver'},{role:'doctor'}]);
  assert.deepEqual(clearEditedField(errors,'caregiver.phone'),errors.slice(1));
  assert.deepEqual(clearEditedField(errors,'patient.phone'),errors);
});
test('local phone errors identify the actual role and preserve unrelated errors', () => {
  assert.equal(localPhoneErrorField('Enter the doctor phone number with country code.',[{role:'doctor'}]),'doctor.phone');
  assert.equal(localPhoneErrorField('Enter the patient phone number with country code (e.g. +91...).'),'patient.phone');
  assert.equal(localPhoneErrorField('Each account must use a different email address.'),null);
});
test('patient and invitation paths have understandable labels', () => {
  assert.equal(authFieldErrors('phone: Invalid phone number')[0].message,'Enter a valid patient phone number with country code.');
  assert.equal(authFieldErrors('phone: Field required',[],'invitation')[0].field,'invitation.phone');
  assert.equal(authFieldErrors('email: Invalid email')[0].message,'Patient email address: Invalid email');
});
