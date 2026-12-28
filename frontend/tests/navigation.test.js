import test from 'node:test';
import assert from 'node:assert/strict';
import { navigationFor, resolveDestination } from '../src/navigation.js';
const care = ['overview','symptoms','reports','history','emergency','security'];
for (const role of ['patient','caregiver','family_member','doctor','admin','technician']) {
  test(role + ' exposes only implemented authorized destinations, including own profile', () => {
    const expected = role === 'admin' ? ['users','security','system'] : role === 'technician' ? ['security','system'] : ['caregiver','family_member','doctor'].includes(role) ? ['overview','symptoms','reports','history','ai','emergency','security'] : care;
    assert.deepEqual(navigationFor(role).map(i => i.id), expected);
    for (const id of expected) assert.equal(resolveDestination(role, id), id);
    for (const id of ['prescriptions','monitoring','notifications','unknown']) assert.equal(resolveDestination(role, id), expected.includes('overview') ? 'overview' : 'security');
    if (role !== 'admin') assert.notEqual(resolveDestination(role, 'users'), 'users');
    if (!['admin','technician'].includes(role)) assert.notEqual(resolveDestination(role, 'system'), 'system');
  });
}
test('unknown roles receive no navigation grants', () => assert.deepEqual(navigationFor('unknown'), []));
