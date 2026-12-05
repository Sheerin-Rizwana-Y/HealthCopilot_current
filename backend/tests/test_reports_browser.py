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

from test_reports import system, pdf_bytes
from app import main, report_worker
from app.config import settings


@pytest.mark.skipif(os.getenv("LIFORA_TEST_BROWSER") != "1", reason="Opt in to installed headless Chrome")
def test_report_browser_upload_view_retry_and_mobile(system, tmp_path):
    import uvicorn
    import websocket

    api, db, user = system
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
        # Authentication is overridden to a synthetic fixture user; no real credentials are used.
        cdp('Page.addScriptToEvaluateOnNewDocument', {'source': "localStorage.setItem('lifora_token', 'synthetic-test-token')"})
        cdp('Page.navigate', {'url': 'http://127.0.0.1:5173/'})
        try:
            wait_until(lambda: evaluate("document.body.innerText.includes('Medical reports')"))
        except AssertionError:
            raise AssertionError('Synthetic browser page: ' + str(evaluate('document.body.innerText'))) from None
        evaluate("[...document.querySelectorAll('button')].find(b=>b.textContent.includes('Medical reports')).click()")
        wait_until(lambda: evaluate("!!document.querySelector('input[type=file]')"))
        path = tmp_path / 'browser-synthetic.pdf'
        path.write_bytes(pdf_bytes())
        doc = cdp('DOM.getDocument')['root']['nodeId']
        node = cdp('DOM.querySelector', {'nodeId': doc, 'selector': 'input[type=file]'})['nodeId']
        cdp('DOM.setFileInputFiles', {'nodeId': node, 'files': [str(path)]})
        click('Upload report')
        wait_until(lambda: evaluate("document.body.innerText.includes('Processing: queued')"))
        assert db.reports.count_documents({}) == 1
        click('View')
        wait_until(lambda: evaluate("!!document.querySelector('.report-viewer iframe')"))
        assert evaluate("document.querySelector('.report-viewer iframe').src.startsWith('blob:')")
        click('Close viewer')
        assert not evaluate("!!document.querySelector('.report-viewer iframe')")
        downloads = tmp_path / 'downloads'
        downloads.mkdir()
        cdp('Browser.setDownloadBehavior', {'behavior': 'allow', 'downloadPath': str(downloads)})
        click('Download')
        downloaded = downloads / 'browser-synthetic.pdf'
        wait_until(downloaded.is_file)
        assert downloaded.read_bytes() == path.read_bytes()
        def fail(*args, **kwargs):
            raise ValueError('synthetic indexing failure')
        report_worker.process_one(db.reports, fail)
        wait_until(lambda: evaluate("document.body.innerText.includes('Retry processing')"))
        click('Retry processing')
        wait_until(lambda: db.reports.find_one({})['index_status'] == 'queued')
        cdp('Emulation.setDeviceMetricsOverride', {'width': 390, 'height': 844, 'deviceScaleFactor': 1, 'mobile': True})
        wait_until(lambda: evaluate('window.innerWidth > 0'))
        assert evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1'), 'Mobile horizontal overflow'
        assert evaluate("[...document.querySelectorAll('button')].some(b=>b.textContent.trim()==='Download' && !b.disabled)")
        click('View')
        wait_until(lambda: evaluate("!!document.querySelector('.report-viewer iframe')"))
        evaluate("[...document.querySelectorAll('button')].find(b=>b.textContent.includes('Sign out')).click()")
        wait_until(lambda: evaluate("!document.querySelector('.report-viewer iframe')"))
        assert not evaluate("localStorage.getItem('lifora_token')")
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
