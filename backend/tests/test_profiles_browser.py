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
def test_profile_browser_all_roles_edit_cancel_password_and_mobile(accounts, tmp_path):
    import uvicorn
    import websocket

    api, db = accounts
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
            wait_until(lambda: evaluate("[...document.querySelectorAll('button')].some(b=>b.textContent.includes('Profile & settings'))"))
            evaluate("[...document.querySelectorAll('button')].find(b=>b.textContent.includes('Profile & settings')).click()")
            wait_until(lambda: evaluate("!!document.querySelector('.profile-header')"))
            assert evaluate("document.querySelector('.profile-header').textContent").find(role.replace('_', ' ')) >= 0
            click('Edit profile')
            wait_until(lambda: evaluate("!!document.querySelector('input[name=full_name]')"))
            fill('input[name=full_name]', 'Cancelled Synthetic')
            click('Cancel')
            assert 'Cancelled Synthetic' not in evaluate("document.querySelector('.profile-header').textContent")
            click('Edit profile')
            fill('input[name=phone]', '123')
            click('Save changes')
            wait_until(lambda: evaluate("document.body.innerText.includes('Enter a phone number with country code')"))
            fill('input[name=phone]', '+919876543210')
            fill('input[name=full_name]', 'Edited Synthetic ' + role)
            fill('input[name=date_of_birth]', '1960-06-15')
            fill('textarea[name=address]', 'Synthetic browser address')
            if role == 'doctor':
                fill('input[name=hospital_clinic]', 'Synthetic clinic')
            click('Save changes')
            wait_until(lambda: evaluate("document.body.innerText.includes('Profile saved.')"))
            assert db.users.find_one({'role': role})['full_name'] == 'Edited Synthetic ' + role
            assert evaluate("!document.querySelector('input[name=email]')")
            if role == 'doctor':
                screenshot('profile-doctor-desktop')
            cdp('Emulation.setDeviceMetricsOverride', {'width': 390, 'height': 844, 'deviceScaleFactor': 1, 'mobile': True})
            assert evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1'), 'Mobile horizontal overflow'
            if role == 'patient':
                screenshot('profile-patient-mobile')
            cdp('Emulation.clearDeviceMetricsOverride')
        # Real backend password change: mismatch feedback, then sign-out and revoked token.
        click('Edit profile'); click('Cancel')
        fill('input[autocomplete=current-password]', 'IncorrectPassword123')
        fill('input[autocomplete=new-password]', 'ChangedBrowser123')
        fill('.security-form label:nth-of-type(3) input', 'ChangedBrowser123')
        click('Update password')
        wait_until(lambda: evaluate("document.body.innerText.includes('Current password is incorrect')"))
        fill('input[autocomplete=current-password]', PASSWORD)
        # Inputs are in separate labels; select the confirmation through its label.
        fill('.security-form label:nth-of-type(3) input', 'WrongConfirm123')
        click('Update password')
        wait_until(lambda: evaluate("document.body.innerText.includes('The new passwords do not match.')"))
        fill('.security-form label:nth-of-type(3) input', 'ChangedBrowser123')
        click('Update password')
        wait_until(lambda: evaluate("!localStorage.getItem('lifora_token')"))
        assert api.get('/api/v1/profile', headers={'Authorization': 'Bearer ' + auth}).status_code == 401
        assert evaluate("document.querySelector('[role=status]').textContent.includes('Password changed')")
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
