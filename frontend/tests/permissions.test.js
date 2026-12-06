import test from 'node:test';
import assert from 'node:assert/strict';
import { can, canOpenTab } from '../src/permissions.js';
test('six-role navigation and action matrix', () => {
  for (const role of ['patient','caregiver','family_member','doctor','admin','technician']) {
    assert.equal(canOpenTab(role,'security'), true);
    assert.equal(canOpenTab(role,'system'), ['admin','technician'].includes(role));
    assert.equal(canOpenTab(role,'users'), role === 'admin');
    assert.equal(canOpenTab(role,'reports'), !['admin','technician'].includes(role));
    assert.equal(can(role,'reading'), ['caregiver','doctor'].includes(role));
    assert.equal(can(role,'adherence'), role === 'caregiver');
    assert.equal(can(role,'contacts'), role === 'patient');
    assert.equal(can(role,'selectPatient'), ['caregiver','family_member','doctor'].includes(role));
    assert.equal(canOpenTab(role,'unregistered'), false);
  }
});
test('missing and unknown grants fail closed', () => {
  for (const role of [null, undefined, 'unknown', 'Admin']) {
    assert.equal(canOpenTab(role,'overview'), false);
    assert.equal(can(role,'self'), false);
  }
  assert.equal(can('admin','future.clinical'), false);
});
