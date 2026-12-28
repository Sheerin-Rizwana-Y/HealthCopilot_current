import test from 'node:test';
import assert from 'node:assert/strict';
import { visibleSections } from '../src/family.js';
import { can, canOpenTab } from '../src/permissions.js';
import { canEditPersonal } from '../src/clinicalCommands.js';
const all = [['readings'], ['records'], ['medications'], ['ai']];
test('family includes authorized conditions, medications and AI sections', () => assert.deepEqual(visibleSections('family_member', all), all));
test('patient view is unchanged', () => assert.equal(visibleSections('patient', all), all));
test('family permission boundaries retain only authorized commands', () => {
  for (const grant of ['personalMedication', 'reports', 'reportWrite', 'notifications', 'respond', 'acknowledge', 'selectPatient']) assert.equal(can('family_member', grant), true, grant);
  for (const grant of ['reading', 'symptom', 'history', 'conditionReport', 'diagnosis', 'adherence', 'contacts', 'resolve', 'alertAcknowledge']) assert.equal(can('family_member', grant), false, grant);
  assert.equal(canOpenTab('family_member', 'ai'), true);
});
test('family may edit active personal records but never prescriptions or closed courses', () => {
  const row = {category:'self_reported', status:'active', applicability:'active'};
  assert.equal(canEditPersonal(row, can('family_member','personalMedication')), true);
  for (const patch of [{category:'doctor_prescribed'}, {status:'completed'}]) assert.equal(canEditPersonal({...row,...patch}, true), false);
});
