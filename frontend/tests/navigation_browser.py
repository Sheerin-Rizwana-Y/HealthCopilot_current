"""PR07 rendered navigation checks. Mocked API only; no backend/database acceptance.
Run with original project .venv Python; set LIFORA_TEST_FRONTEND_URL for production preview.
Uses the repository's existing Chrome/CDP + websocket-client approach.
"""
import base64
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
from urllib.request import urlopen
import websocket

from auth_browser import FIXTURE as AUTH_FIXTURE
ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / 'docs/pr07-screenshots'
CHROME = os.getenv('LIFORA_TEST_CHROME', r'C:/Program Files/Google/Chrome/Application/chrome.exe')
URL = os.getenv('LIFORA_TEST_FRONTEND_URL', 'http://127.0.0.1:5178/')

FIXTURE = AUTH_FIXTURE + r"""
window.__role = sessionStorage.getItem('test_role') || 'patient';
window.__mode = 'valid';
window.__profileComplete = true;
window.__delay = '';
window.__denied = '';
window.__unavailable = '';
window.__pending = [];
window.__requests = [];
window.__created = 0;
window.__revoked = 0;
const oldCreate = URL.createObjectURL;
const oldRevoke = URL.revokeObjectURL;
URL.createObjectURL = (...args) => { __created++; return oldCreate(...args); };
URL.revokeObjectURL = (...args) => { __revoked++; return oldRevoke(...args); };
const authFetch = window.fetch;
window.fetch = async (url, options = {}) => {
  if (!String(url).startsWith('http://127.0.0.1:8000/api/v1')) return authFetch(url, options);
  const path = String(url).split('/api/v1')[1];
  __requests.push({path,method:options.method || 'GET',cache:options.cache,bearer:!!options.headers?.Authorization});
  const reply = (body,status=200) => new Response(JSON.stringify(body),{status,headers:{'Content-Type':'application/json'}});
  if (__delay && path.includes(__delay)) return new Promise(resolve => __pending.push({path,resolve}));
  if (__unavailable && path.includes(__unavailable)) return reply({detail:'Synthetic service unavailable'},503);
  if (__denied && path.startsWith(__denied)) return reply({detail:'Not permitted'},403);
  if (path.startsWith('/auth/') || path.startsWith('/profile') || ['expired','deactivated'].includes(__mode)) return authFetch(url,options);
  if (path === '/patients') return reply(['admin','technician'].includes(__role) ? [] : (__role === 'patient' ? ['A'] : ['A','B']).map(id=>({patient_id:id,display_name:'Synthetic patient '+id,synthetic:true})));
  if (path === '/system/status') return reply({rag:{scripts:{}},privacy:{},ml:{},database:'Synthetic fixture',emergency_monitoring:{}});
  if (path.startsWith('/admin/')) return reply([]);
  if (path.startsWith('/patients/')) {
    const id = path.split('/')[2];
    if (path.includes('/reports')) {
      const report={report_id:'SYNTHETIC-R',original_filename:'Synthetic-'+id+'.pdf',index_status:'failed',category:'general',uploader_name:'Synthetic Account',uploader_role:__role};
      if (path.endsWith('/view') || path.endsWith('/download')) return new Response(new Blob(['%PDF-1.4\n% Synthetic test only\n%%EOF'],{type:'application/pdf'}));
      if (path.endsWith('/retry')) return reply({report:{...report,index_status:'queued'}});
      if (options.method === 'POST') return reply({message:'Synthetic upload fixture accepted; no backend storage.'});
      return reply([report]);
    }
    if (path.endsWith('/dashboard')) return reply({latest_vitals:{heart_rate_bpm:id==='A'?71:89,spo2_percent:98,temperature_c:36.8,recorded_at:'2026-12-23T09:00:00Z'},unacknowledged_alert_count:0});
    if (path.endsWith('/emergency')) return reply({active_events:[],monitoring_status:'insufficient_data'});
    if (path.endsWith('/explain')) return reply({answer:'Synthetic explanation '+id,mode:'mocked_fixture',sources:[]});
    return reply([]);
  }
  throw Error('Unexpected isolated request: '+path);
};

"""

def run():
    with socket.socket() as check:
        check.bind(('127.0.0.1', 9237))
    SHOTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='lifora_pr07_browser_') as temp:
        proc = subprocess.Popen([CHROME, '--headless=new', '--no-first-run', '--no-default-browser-check',
            '--disable-background-networking','--disable-sync','--disable-extensions',
            '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1',
            '--remote-debugging-port=9237', '--user-data-dir=' + temp, 'about:blank'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        ws = None
        try:
            def wait(predicate):
                deadline = time.monotonic() + 12
                while time.monotonic() < deadline:
                    if predicate(): return
                    time.sleep(.08)
                raise AssertionError('Browser condition timed out')
            endpoints=[]
            def ready():
                try:
                    with urlopen('http://127.0.0.1:9237/json',timeout=1) as response:
                        endpoints.extend(p['webSocketDebuggerUrl'] for p in json.load(response) if p['type']=='page')
                    return bool(endpoints)
                except OSError: return False
            wait(ready)
            ws=websocket.create_connection(endpoints[0],suppress_origin=True,timeout=15)
            seq=0
            def cdp(method,params=None):
                nonlocal seq
                seq+=1
                ws.send(json.dumps({'id':seq,'method':method,'params':params or {}}))
                while True:
                    result=json.loads(ws.recv())
                    if result.get('id')==seq:
                        assert 'error' not in result, 'CDP command failed'
                        return result.get('result',{})
            def js(expression):
                result=cdp('Runtime.evaluate',{'expression':expression,'returnByValue':True,'awaitPromise':True})
                assert 'exceptionDetails' not in result, 'Browser script failed: ' + expression[:140]
                return result.get('result',{}).get('value')
            def present(text):
                return js('document.body.innerText.includes('+json.dumps(text)+')')
            def click(text):
                assert js("!![...document.querySelectorAll('button')].find(b=>b.textContent.includes("+json.dumps(text)+"))"), 'Button missing: '+text
                js("[...document.querySelectorAll('button')].find(b=>b.textContent.includes("+json.dumps(text)+")).click()")
            def fill(selector,value):
                js("(()=>{const e=document.querySelector("+json.dumps(selector)+");Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(e,"+json.dumps(value)+");e.dispatchEvent(new Event('input',{bubbles:true}));})()")
            def submit(selector='form'):
                js("document.querySelector("+json.dumps(selector)+").dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))")
            def viewport(width,height):
                cdp('Emulation.setDeviceMetricsOverride',{'width':width,'height':height,'deviceScaleFactor':1,'mobile':width<600})
            def shot(name):
                time.sleep(.25)  # Let inherited color transitions settle before capturing active state.
                layout()
                SHOTS.joinpath(name+'.png').write_bytes(base64.b64decode(cdp('Page.captureScreenshot',{'captureBeyondViewport':False})['data']))
            def navigate(invite=False):
                cdp('Page.navigate',{'url':URL+('?invite='+'s'*40 if invite else '')})
                wait(lambda: js("!!document.querySelector('.pr06-auth')"))
            count=0
            def passed(label):
                nonlocal count
                count+=1
                print('PASS:',label,flush=True)
            cdp('Page.enable')
            cdp('Page.addScriptToEvaluateOnNewDocument',{'source':FIXTURE})
            def select(selector,value):
                js("(()=>{const e=document.querySelector("+json.dumps(selector)+");Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(e,"+json.dumps(value)+");e.dispatchEvent(new Event('change',{bubbles:true}));})()")
            def press(key,code,number,modifiers=0):
                cdp('Input.dispatchKeyEvent',{'type':'keyDown','key':key,'code':code,'windowsVirtualKeyCode':number,'modifiers':modifiers})
                cdp('Input.dispatchKeyEvent',{'type':'keyUp','key':key,'code':code,'windowsVirtualKeyCode':number,'modifiers':modifiers})
            def nav(destination):
                wait(lambda:js("!!document.querySelector('[data-destination="+destination+"]')"))
                js("document.querySelector('[data-destination="+destination+"]').click()")
                wait(lambda:js("document.querySelector('[data-destination="+destination+"]')?.getAttribute('aria-current')==='page'"))
            def account(role,hash=''):
                js("localStorage.setItem('lifora_token','synthetic-browser-fixture-only');sessionStorage.setItem('test_role',"+json.dumps(role)+")")
                cdp('Page.navigate',{'url':URL+'?fixture='+role+'&run='+str(time.monotonic())+hash})
                wait(lambda:js("!!document.querySelector('.pr07-shell')"))
                if role not in ['admin','technician']: wait(lambda:present('Synthetic patient A'))
                else: wait(lambda:present('Personal information'))
            def layout():
                assert js('document.documentElement.scrollWidth <= innerWidth'), 'Horizontal overflow'
                assert js("[...document.querySelectorAll('.pr07-header button')].every(e=>{const r=e.getBoundingClientRect();return !r.width || (r.left>=0&&r.right<=innerWidth+1&&r.height>=44)})"), 'Header control clipped'
            viewport(1440,900)
            navigate()
            for role in ['patient','caregiver','family_member','doctor','admin','technician']:
                account(role)
                expected=['users','security','system'] if role=='admin' else ['security','system'] if role=='technician' else ['overview','symptoms','reports','history','emergency','security']
                assert js("[...document.querySelectorAll('[data-destination]')].map(e=>e.dataset.destination)")==expected
                assert js("!!document.querySelector('#patient-select')")==(role in ['caregiver','family_member','doctor'])
                assert present('Add a reading')==(role in ['caregiver','doctor'])
                if role=='caregiver':
                    js("document.querySelector('[aria-label=\"Expand navigation\"]').click()")
                    assert js("localStorage.getItem('lifora_nav_expanded')")=='true'
                if role=='admin': nav('users');wait(lambda:present('User management'))
                if role=='technician': nav('system');wait(lambda:js("__requests.some(r=>r.path==='/system/status')"))
                shot(role+'-navigation')
                nav('security');wait(lambda:present('Personal information'))
                if role=='doctor':
                    assert present('Hospital / clinic') or present('Hospital')
                    shot('profile-settings')
                passed(role+' navigation, active state, profile access and clinical-control restrictions')
            if os.getenv('LIFORA_PR07_ROLE_CAPTURES_ONLY') == '1':
                print('Six role captures and profile capture refreshed after transition settling.',flush=True)
                return
            # Unauthorized URLs never mount privileged destinations or call their APIs.
            account('family_member','#users')
            wait(lambda:present('not available for your role'))
            assert not js("__requests.some(r=>r.path.startsWith('/admin/'))")
            assert js("document.querySelector('[data-destination=overview]').getAttribute('aria-current')")=='page'
            js("location.hash='system'")
            wait(lambda:present('not available for your role'))
            assert not js("__requests.some(r=>r.path.startsWith('/system/'))")
            passed('unauthorized direct URLs and history navigation remain guarded')
            account('caregiver')
            assert js("!!document.querySelector('.is-expanded')")
            js("document.querySelector('[aria-label=\"Collapse navigation\"]').click()")
            assert js("localStorage.getItem('lifora_nav_expanded')")=='false'
            assert js("Math.round(document.querySelector('.pr07-sidebar').getBoundingClientRect().width)")==76
            shot('desktop-collapsed')
            js("document.querySelector('[aria-label=\"Expand navigation\"]').click()")
            assert js("Math.round(document.querySelector('.pr07-sidebar').getBoundingClientRect().width)")==240
            shot('desktop-expanded')
            passed('compact and expanded widths, accessible labels and persisted boolean preference')
            viewport(390,844);time.sleep(.15);shot('mobile-closed')
            js("document.querySelector('.mobile-menu').click()")
            wait(lambda:js("document.querySelector('.pr07-main').inert"))
            assert js("document.activeElement.getAttribute('aria-label')")=='Close navigation'
            assert js("document.querySelector('.mobile-menu').getAttribute('aria-expanded')")=='true'
            press('Tab','Tab',9,8)
            assert js("document.activeElement.getAttribute('aria-label')")=='Sign out'
            press('Tab','Tab',9)
            assert js("document.activeElement.getAttribute('aria-label')")=='Close navigation'
            shot('mobile-open')
            assert js("document.body.style.overflow")=='hidden'
            viewport(390,600);time.sleep(.1)
            js("document.querySelector('.pr07-sidebar').scrollTop=900")
            assert js("document.querySelector('.pr07-sidebar').scrollTop")>0
            viewport(390,844)
            press('Escape','Escape',27)
            wait(lambda:js("!document.querySelector('.pr07-main').inert"))
            assert js("document.activeElement.className")=='mobile-menu'
            js("document.querySelector('.mobile-menu').click();document.querySelector('.pr07-sidebar').scrollTop=0")
            time.sleep(.1);js("document.querySelector('.pr07-backdrop').click()")
            wait(lambda:js("!document.querySelector('.pr07-backdrop')"))
            assert js("document.activeElement.className")=='mobile-menu'
            js("document.querySelector('.mobile-menu').click()")
            time.sleep(.1);nav('security')
            wait(lambda:present('Personal information'))
            assert not js("document.querySelector('.pr07-main').inert")
            shot('mobile-profile-settings')
            js("document.querySelector('.mobile-menu').click()")
            wait(lambda:js("document.querySelector('.pr07-main').inert"))
            js("history.back()")
            wait(lambda:js("document.querySelector('[data-destination=overview]').getAttribute('aria-current')==='page' && !document.querySelector('.pr07-main').inert"))
            assert js("document.activeElement.className")=='mobile-menu'
            passed('mobile open/close, Escape, backdrop, focus trap/return, inert background, scrolling, navigation and browser-history close')
            viewport(1440,900);account('caregiver')
            # Delayed explanation deliberately ignores AbortSignal to test late-response rejection.
            js("window.__delay='/explain'")
            js("document.querySelector('.explain-form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))")
            wait(lambda:js('__pending.length>0'))
            select('#patient-select','B')
            wait(lambda:present('Synthetic patient B'))
            assert not present('Synthetic patient A') or js("document.querySelector('#patient-select').value")=='B'
            assert not present('Explanation generated')
            js("window.__delay='';__pending.splice(0).forEach(p=>p.resolve(new Response(JSON.stringify({answer:'STALE-A-ANSWER'}),{headers:{'Content-Type':'application/json'}})))")
            time.sleep(.2)
            assert not present('STALE-A-ANSWER')
            nav('symptoms');wait(lambda:present('Record a symptom'))
            fill('input[placeholder="e.g. dizziness"]','Synthetic patient B draft')
            select('#patient-select','A');wait(lambda:present('Record a symptom'))
            assert js("document.querySelector('input[placeholder=\"e.g. dizziness\"]').value")==''
            select('#patient-select','B');wait(lambda:present('Record a symptom'))
            passed('patient switch clears explanation and clinical drafts; rejects old patient response')
            nav('reports');wait(lambda:present('Synthetic-B.pdf'))
            js("(()=>{const file=new File(['%PDF-1.4 Synthetic fixture'],'synthetic-upload.pdf',{type:'application/pdf'});const dt=new DataTransfer();dt.items.add(file);const e=document.querySelector('input[type=file]');e.files=dt.files;e.dispatchEvent(new Event('change',{bubbles:true}));})()")
            click('Upload report');wait(lambda:present('Synthetic upload fixture accepted'))
            click('Retry processing');wait(lambda:present('Processing queued again'))
            click('View');wait(lambda:js("!!document.querySelector('.report-viewer iframe')"))
            assert js('__created')>0
            click('Close viewer');assert js('__revoked')>0
            cdp('Browser.setDownloadBehavior',{'behavior':'deny'})
            click('Download');wait(lambda:js("__requests.some(r=>r.path.endsWith('/download'))"))
            assert js("__requests.filter(r=>r.path.includes('/reports')).every(r=>r.cache==='no-store'&&r.bearer)")
            js("window.__delay='/view'");click('View');wait(lambda:js('__pending.length>0'))
            created=js('__created')
            select('#patient-select','A');wait(lambda:present('Synthetic-A.pdf'))
            assert not js("document.querySelector('.report-viewer')")
            assert js("document.querySelector('input[type=file]').files.length")==0
            js("window.__delay='';__pending.splice(0).forEach(p=>p.resolve(new Response(new Blob(['synthetic old PDF']))))")
            time.sleep(.2);assert js('__created')==created
            passed('report upload/status/retry/view/download contracts, blob cleanup and patient-switch file/viewer clearing')
            js("window.__denied='/patients/A/reports'")
            nav('overview');nav('reports')
            wait(lambda:present('Access to that patient is no longer available'))
            assert js("!!localStorage.getItem('lifora_token')")
            assert js("document.querySelector('#patient-select').value")==''
            assert not js("[...document.querySelector('#patient-select').options].some(o=>o.value==='A')")
            nav('security');wait(lambda:present('Personal information'))
            js("window.__denied=''");select('#patient-select','B');nav('reports');wait(lambda:present('Synthetic-B.pdf'))
            passed('revoked patient association clears only protected patient scope; profile and other patient remain authorized')
            account('caregiver');js("window.__unavailable='/dashboard'");select('#patient-select','B')
            wait(lambda:present('Patient information is unavailable'))
            assert not present('No open prototype alerts') and not js("document.querySelector('.metric-grid')")
            js("window.__unavailable='/reports'");nav('reports')
            wait(lambda:present('Report availability is unknown'))
            assert not present('No reports uploaded yet')
            passed('failed patient and report loads do not masquerade as empty or normal states')
            account('admin');js("window.__denied='/system/status'");nav('system')
            wait(lambda:present('This page is unavailable because access was denied'))
            nav('security');wait(lambda:present('Personal information'))
            assert js("!!localStorage.getItem('lifora_token')")
            assert not present('Synthetic fixture')
            passed('operational 403 clears affected destination without logging out or blocking own profile')
            for mode in ['expired','deactivated']:
                account('caregiver');js("window.__mode="+json.dumps(mode));js("document.querySelector('[data-destination=security]').click()")
                wait(lambda:js("!!document.querySelector('.pr06-auth')"))
                assert not js("localStorage.getItem('lifora_token')")
            passed('401 and account deactivation clear protected session and navigation')
            account('caregiver');nav('reports');wait(lambda:present('Synthetic-A.pdf'))
            js("window.__delay='/view'");click('View');wait(lambda:js('__pending.length>0'))
            created=js('__created')
            js("document.querySelector('.header-logout').click()")
            wait(lambda:js("!!document.querySelector('.pr06-auth')"))
            js("__pending.splice(0).forEach(p=>p.resolve(new Response(new Blob(['old account PDF']))))")
            time.sleep(.2)
            assert js('__created')==created and not js("localStorage.getItem('lifora_token')")
            assert js('location.hash')==''
            assert not js("document.querySelector('.pr07-main')")
            passed('logout discards outstanding blobs and clears protected content and URL')
            account('caregiver');viewport(390,844)
            wait(lambda:js("!!document.querySelector('[aria-label=\"Close navigation\"]')"))
            js("document.querySelector('.mobile-menu').click()")
            wait(lambda:js("document.querySelector('.pr07-main').inert"))
            js("localStorage.setItem('lifora_token','synthetic-next-session');sessionStorage.setItem('test_role','technician');window.__role='technician';window.dispatchEvent(new StorageEvent('storage',{key:'lifora_token',newValue:'synthetic-next-session'}))")
            wait(lambda:present('Personal information'))
            assert not js("document.querySelector('.pr07-main').inert")
            assert not js("document.querySelector('[data-destination=reports]')")
            assert not js("document.querySelector('.pr07-backdrop')")
            passed('cross-tab account change clears drawer, patient data and prior role navigation')
            print(f'{count}/{count} PR07 browser groups passed; mocked API only; real backend acceptance pending PR20.',flush=True)
        finally:
            if ws:
                try: ws.send(json.dumps({'id':99999,'method':'Browser.close'}))
                except websocket.WebSocketException: pass
                ws.close()
            try: proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.terminate(); proc.wait(timeout=15)

if __name__ == '__main__':
    run()
