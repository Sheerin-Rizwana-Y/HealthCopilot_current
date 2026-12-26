import test from 'node:test';
import assert from 'node:assert/strict';
import { searchPatients } from '../src/doctor.js';
const list = [{ patient_id: 'p-1', display_name: 'Asha' }, { patient_id: 'p-2' }];
test('blank search returns the authorized list', () => assert.equal(searchPatients(list, ' '), list));
test('matches name or id', () => {
  assert.deepEqual(searchPatients(list, 'ash'), [list[0]]);
  assert.deepEqual(searchPatients(list, 'P-2'), [list[1]]);
});
