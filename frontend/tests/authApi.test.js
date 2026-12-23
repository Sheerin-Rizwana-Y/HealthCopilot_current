import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

// Substitute only Vite's environment binding; execute the unchanged API client.
const source = (await readFile(new URL('../src/api.js', import.meta.url), 'utf8'))
  .replace('import.meta.env.VITE_API_BASE_URL', 'undefined');
const { api } = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
test('authentication API contract, field errors and revocation events', async (t) => {
  const originalFetch = globalThis.fetch;
  const originalWindow = globalThis.window;
  const events = [];
  globalThis.window = { dispatchEvent: (event) => events.push(event) };
  try {
    await t.test('login sends username/password only', async () => {
      globalThis.fetch = async (url, request) => {
        assert.match(url, /\/auth\/login$/);
        assert.deepEqual(JSON.parse(request.body), { username: 'synthetic@example.invalid', password: 'Synthetic1234' });
        return Response.json({ access_token: 'synthetic-test-only' });
      };
      assert.equal((await api('/auth/login', { method: 'POST', body: { username: 'synthetic@example.invalid', password: 'Synthetic1234' } })).access_token, 'synthetic-test-only');
    });
    await t.test('invalid credentials remain visible without a session', async () => {
      globalThis.fetch = async () => Response.json({ detail: 'Incorrect email/username or password' }, { status: 401 });
      await assert.rejects(api('/auth/login', { method: 'POST' }), /Incorrect email/);
      assert.equal(events.length, 0);
    });
    await t.test('backend field errors retain nested field locations', async () => {
      globalThis.fetch = async () => Response.json({ detail: [{ loc: ['body', 'linked_contacts', 0, 'phone'], msg: 'Phone is required' }] }, { status: 422 });
      await assert.rejects(api('/auth/register', { method: 'POST' }), /linked_contacts\.0\.phone: Phone is required/);
    });
    await t.test('duplicate accounts retain backend feedback', async () => {
      globalThis.fetch = async () => Response.json({ detail: 'An account already exists for this email address' }, { status: 409 });
      await assert.rejects(api('/auth/register', { method: 'POST' }), /account already exists/);
    });
    await t.test('expired and deactivated sessions dispatch revocation', async () => {
      for (const status of [401, 403]) {
        globalThis.fetch = async () => Response.json({ detail: 'Access denied' }, { status });
        await assert.rejects(api('/profile', { token: 'synthetic-test-only' }), /Access denied/);
      }
      assert.equal(events.length, 2);
      assert.ok(events.every((event) => event.type === 'lifora-access-denied' && event.detail.token === 'synthetic-test-only'));
    });
    await t.test('network failures reject without inventing success', async () => {
      globalThis.fetch = async () => { throw new TypeError('Failed to fetch'); };
      await assert.rejects(api('/auth/login', { method: 'POST' }), /Failed to fetch/);
    });
  } finally { globalThis.fetch = originalFetch; globalThis.window = originalWindow; }
});
