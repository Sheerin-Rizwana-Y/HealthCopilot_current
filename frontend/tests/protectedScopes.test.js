import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
const source = (await readFile(new URL('../src/api.js', import.meta.url), 'utf8')).replace('import.meta.env.VITE_API_BASE_URL', 'undefined');
const { api, reportBlob, beginProtectedScope, ApiError } = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
const token = 'synthetic-scope-fixture';
test('protected requests preserve contracts and reject obsolete responses', async (t) => {
  const oldFetch = globalThis.fetch, oldWindow = globalThis.window;
  let events = [];
  globalThis.window = { dispatchEvent: event => events.push(event) };
  try {
    await t.test('bearer, no-store and status information are preserved', async () => {
      const scope = beginProtectedScope(token);
      globalThis.fetch = async (_, options) => {
        assert.equal(options.cache, 'no-store');
        assert.equal(options.headers.Authorization, 'Bearer ' + token);
        assert.equal(options.signal, scope.signal);
        return Response.json({detail:'Unavailable'}, {status:503});
      };
      await assert.rejects(api('/patients/A/reports', {token}), error => error instanceof ApiError && error.status === 503 && error.path === '/patients/A/reports');
      scope.dispose();
    });
    for (const status of [200,401,403]) await t.test('late ' + status + ' after patient switch cannot render or revoke the next scope', async () => {
      events = [];
      const before = beginProtectedScope(token);
      let resolve;
      globalThis.fetch = () => new Promise(r => { resolve = r; }); // Deliberately ignores cancellation.
      const pending = api('/patients/A/dashboard', {token});
      const after = beginProtectedScope(token);
      assert.ok(before.signal.aborted);
      resolve(Response.json({detail:'Access denied', marker:'old-patient'}, {status}));
      await assert.rejects(pending, {name:'AbortError'});
      assert.equal(events.length, 0);
      assert.equal(after.signal.aborted, false);
      after.dispose();
    });
    await t.test('logout rejects JSON after body decoding and stale authenticated report blobs', async () => {
      for (const blob of [false,true]) {
        const scope = beginProtectedScope(token);
        let resolve;
        globalThis.fetch = async () => ({ok:true,headers:new Headers({'content-type':'application/json'}),json:() => new Promise(r => {resolve=r;}),blob:() => new Promise(r => {resolve=r;})});
        const pending = blob ? reportBlob('/patients/A/reports/R/view', token) : api('/profile',{token});
        await new Promise(r => setImmediate(r));
        scope.dispose();
        resolve(blob ? new Blob(['synthetic']) : {full_name:'old account'});
        await assert.rejects(pending,{name:'AbortError'});
      }
    });
    await t.test('401/account deactivation revoke session; patient and operational 403 stay scope-specific', async () => {
      events=[];
      const scope=beginProtectedScope(token);
      for (const [path,status,detail,type] of [
        ['/profile',401,'Expired','lifora-access-denied'],
        ['/profile',403,'Access denied','lifora-access-denied'],
        ['/patients/A/reports',403,'Access denied','lifora-scope-denied'],
        ['/system/status',403,'Not permitted','lifora-scope-denied'],
      ]) {
        globalThis.fetch=async()=>Response.json({detail},{status});
        await assert.rejects(api(path,{token}),error=>error.status===status);
        assert.equal(events.at(-1).type,type);
      }
      assert.equal(events[2].detail.patientId,'A');
      assert.equal(events[3].detail.patientId,null);
      assert.equal(scope.signal.aborted,false);
      scope.dispose();
    });
    await t.test('report denials preserve status, bearer and patient scope', async () => {
      const scope=beginProtectedScope(token);
      globalThis.fetch=async(_,options)=>{
        assert.equal(options.headers.Authorization,'Bearer '+token);
        assert.equal(options.cache,'no-store');
        return Response.json({detail:'Forbidden'},{status:403});
      };
      await assert.rejects(reportBlob('/patients/A/reports/R/download',token),error=>error.status===403);
      assert.equal(events.at(-1).detail.patientId,'A');
      scope.dispose();
    });
    await t.test('caller cancellation and independent account scopes remain separate', async () => {
      const first=beginProtectedScope(token), second=beginProtectedScope('synthetic-other');
      const caller=new AbortController(); caller.abort();
      await assert.rejects(api('/profile',{token,signal:caller.signal}),{name:'AbortError'});
      first.dispose();
      assert.equal(second.signal.aborted,false);
      second.dispose();
    });
  } finally { globalThis.fetch=oldFetch; globalThis.window=oldWindow; }
});
