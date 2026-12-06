"""Opt-in real Chrome smoke test using installed Chrome and CDP; no driver downloads."""
import functools
import json
import os
import socket
import subprocess
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

import pytest

from test_profiles import accounts, login, ROLES, PASSWORD
from app import main
from app.config import settings


@pytest.mark.skipif(os.getenv("LIFORA_TEST_BROWSER") != "1", reason="Opt in to installed headless Chrome")
def test_permissions_browser_roles_switch_revocation_and_logout(accounts, tmp_path, monkeypatch):
    import uvicorn
    import websocket

    api, db = accounts
    monkeypatch.setattr(main, "answer_question", lambda **kwargs: {"answer": "OLD_PATIENT_EXPLANATION_MARKER"})
    chrome = os.environ['LIFORA_TEST_CHROME']
    root = Path(__file__).resolve().parents[2]
    assert (root / 'frontend' / 'dist' / 'index.html').is_file(), 'Build frontend first'
    # Fail rather than touching any service already bound to the app/test ports.
    for port in [8000, 5173, 9228]:
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', port))

    class QuietHandler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass
    handler = functools.partial(QuietHandler, directory=str(root / 'frontend' / 'dist'))
    web = ThreadingHTTPServer(('127.0.0.1', 5173), handler)
    server = uvicorn.Server(uvicorn.Config(main.app, host='127.0.0.1', port=8000,
        lifespan='off', access_log=False, log_level='critical'))
    web_thread = threading.Thread(target=web.serve_forever, daemon=True)
    api_thread = threading.Thread(target=server.run, daemon=True)
    process = None
    ws = None
    web_thread.start()
    api_thread.start()

    def wait_until(predicate, timeout=15):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if predicate():
                return
            time.sleep(0.15)
        raise AssertionError('Browser condition timed out')

    try:
        wait_until(lambda: server.started)
        process = subprocess.Popen([chrome, '--headless=new', '--no-first-run', '--no-default-browser-check',
            '--disable-background-networking', '--disable-sync', '--disable-extensions',
            '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1',
            '--remote-debugging-port=9228', f'--user-data-dir={tmp_path / "chrome"}',
            '--window-size=1280,900', 'about:blank'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        endpoint = []
        def ready():
            try:
                with urlopen('http://127.0.0.1:9228/json', timeout=1) as response:
                    pages = json.load(response)
                endpoint.extend([p['webSocketDebuggerUrl'] for p in pages if p['type'] == 'page'])
                return bool(endpoint)
            except OSError:
                return False
        wait_until(ready)
        ws = websocket.create_connection(endpoint[0], suppress_origin=True, timeout=10)
        sequence = 0
        def cdp(method, params=None):
            nonlocal sequence
            sequence += 1
            ws.send(json.dumps({'id': sequence, 'method': method, 'params': params or {}}))
            while True:
                response = json.loads(ws.recv())
                if response.get('id') == sequence:
                    assert 'error' not in response, response.get('error')
                    return response.get('result', {})
        def evaluate(expression):
            result = cdp('Runtime.evaluate', {'expression': expression, 'returnByValue': True, 'awaitPromise': True})
            assert 'exceptionDetails' not in result, 'Browser script failed'
            return result.get('result', {}).get('value')
        def click(label):
            return evaluate(f"[...document.querySelectorAll('button')].find(b => b.textContent.trim() === {json.dumps(label)})?.click()")
        cdp('Page.enable')
        import base64
        screenshots = Path(os.environ.get('LIFORA_TEST_SCREENSHOTS', str(tmp_path / 'screenshots')))
        screenshots.mkdir(parents=True, exist_ok=True)
        def fill(selector, value):
            evaluate("(() => { const e = document.querySelector(" + json.dumps(selector) + "); Object.getOwnPropertyDescriptor(e.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype, 'value').set.call(e," + json.dumps(value) + "); e.dispatchEvent(new Event('input', {bubbles:true})); })()")
        def screenshot(name):
            screenshots.joinpath(name + '.png').write_bytes(base64.b64decode(cdp('Page.captureScreenshot', {'captureBeyondViewport': True})['data']))
        cdp('Page.navigate', {'url': 'http://127.0.0.1:5173/'})
        wait_until(lambda: evaluate("location.origin === 'http://127.0.0.1:5173'"))
        for role in ROLES:
            auth = login(api, role)['Authorization'].removeprefix('Bearer ')
            evaluate("localStorage.setItem('lifora_token', " + json.dumps(auth) + ")")
            cdp('Page.reload')
            wait_until(lambda: evaluate("!!document.querySelector('.side-nav')"))
            nav = evaluate("document.querySelector('.side-nav').innerText")
            assert ('Medical reports' in nav) == (role in ROLES[:4])
            assert ('System status' in nav) == (role in ['admin','technician'])
            assert ('User management' in nav) == (role == 'admin')
            assert evaluate("!!document.querySelector('#patient-select')") == (role in ['caregiver','family_member','doctor'])
            assert evaluate("document.body.innerText.includes('Add a reading')") == (role in ['caregiver','doctor'])
            if role in ROLES[:4]:
                evaluate("[...document.querySelectorAll('.side-nav button')].find(b=>b.textContent.includes('History & medicines')).click()")
                assert evaluate("[...document.querySelectorAll('button')].some(b=>b.textContent.includes('Save medication'))") == (role in ['patient','family_member','doctor'])
                assert evaluate("!!document.querySelector('option[value=diagnosis]')") == (role == 'doctor')
            if role in ['admin','technician']:
                evaluate("[...document.querySelectorAll('.side-nav button')].find(b=>b.textContent.includes('System status')).click()")
                wait_until(lambda: evaluate("!!document.querySelector('.system-grid')"))
            if role == 'technician':
                screenshot('permissions-technician-desktop')
            if role == 'patient':
                screenshot('permissions-patient-desktop')
        # Multiple authorized patients. A pending request and unsaved form belong to the old workspace.
        db.users.update_one({'role':'caregiver'}, {'$set':{'patient_ids':['SYN-A','SYN-B']}})
        db.history.insert_one({'patient_id':'SYN-A','name':'OLD_PATIENT_PRIVATE_MARKER','verification_status':'unverified'})
        db.history.insert_one({'patient_id':'SYN-B','name':'NEW_PATIENT_MARKER','verification_status':'unverified'})
        auth = login(api,'caregiver')['Authorization'].removeprefix('Bearer ')
        evaluate("localStorage.setItem('lifora_token', " + json.dumps(auth) + ")")
        cdp('Page.reload')
        wait_until(lambda: evaluate("!!document.querySelector('#patient-select')"))
        evaluate("[...document.querySelectorAll('.side-nav button')].find(b=>b.textContent.includes('History & medicines')).click()")
        wait_until(lambda: evaluate("document.body.innerText.includes('OLD_PATIENT_PRIVATE_MARKER')"))
        fill('form.stack input', 'UNSAVED_PRIVATE_MARKER')
        evaluate("window.originalFetch = window.fetch; window.fetch = (...args) => window.originalFetch(...args).then(r => String(args[0]).includes('/SYN-A/') ? new Promise(resolve => setTimeout(()=>resolve(r), 1800)) : r)")
        evaluate("[...document.querySelectorAll('.side-nav button')].find(b=>b.textContent.includes('Overview')).click()")
        evaluate("document.querySelector('.explain-form').requestSubmit()")
        evaluate("(() => {const e=document.querySelector('#patient-select'); e.value='SYN-B'; e.dispatchEvent(new Event('change',{bubbles:true}));})()")
        wait_until(lambda: evaluate("document.querySelector('#patient-select')?.value === 'SYN-B'"))
        evaluate("[...document.querySelectorAll('.side-nav button')].find(b=>b.textContent.includes('History & medicines')).click()")
        wait_until(lambda: evaluate("document.body.innerText.includes('NEW_PATIENT_MARKER')"))
        time.sleep(2)
        assert not evaluate("document.body.innerText.includes('OLD_PATIENT_PRIVATE_MARKER')")
        assert not evaluate("document.body.innerText.includes('OLD_PATIENT_EXPLANATION_MARKER')")
        assert not evaluate("[...document.querySelectorAll('input')].some(e=>e.value === 'UNSAVED_PRIVATE_MARKER')")
        screenshot('permissions-caregiver-patient-switch')
        # Revocation is checked on polling and clears the whole session, including old medical state.
        db.users.update_one({'role':'caregiver'}, {'$set':{'patient_ids':[]}})
        wait_until(lambda: evaluate("!localStorage.getItem('lifora_token')"), timeout=15)
        assert not evaluate("document.body.innerText.includes('NEW_PATIENT_MARKER')")
        assert evaluate("document.body.innerText.includes('access changed')")
        auth = login(api,'doctor')['Authorization'].removeprefix('Bearer ')
        evaluate("localStorage.setItem('lifora_token', " + json.dumps(auth) + ")")
        cdp('Page.reload')
        wait_until(lambda: evaluate("!!document.querySelector('.signout')"))
        evaluate("document.querySelector('.signout').click()")
        wait_until(lambda: evaluate("!document.querySelector('.side-nav')"))
        assert not evaluate("document.body.innerText.includes('OLD_PATIENT_PRIVATE_MARKER')")
        assert not evaluate("document.body.innerText.includes('OLD_PATIENT_EXPLANATION_MARKER')")
    finally:
        if ws:
            ws.close()
        if process:
            process.terminate()
            process.wait(timeout=15)
        server.should_exit = True
        web.shutdown()
        web.server_close()
        api_thread.join(timeout=10)
        web_thread.join(timeout=10)
