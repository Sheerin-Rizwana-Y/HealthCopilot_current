import test from 'node:test';
import assert from 'node:assert/strict';
import { visibleSections } from '../src/family.js';
const all = [['readings'], ['records'], ['medications'], ['ai']];
test('family sees only family sections', () => assert.deepEqual(visibleSections('family_member', all), [['readings'], ['medications']]));
test('patient view is unchanged', () => assert.equal(visibleSections('patient', all), all));
