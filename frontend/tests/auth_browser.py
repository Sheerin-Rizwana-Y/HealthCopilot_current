"""PR06 rendered UI checks. Mocked API only; no backend/database/end-to-end claim.
Run with original project .venv Python while the isolated frontend runs on port 5176.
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

ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / 'docs/pr06-screenshots'
CHROME = os.getenv('LIFORA_TEST_CHROME', r'C:/Program Files/Google/Chrome/Application/chrome.exe')
URL = os.getenv('LIFORA_TEST_FRONTEND_URL', 'http://127.0.0.1:5176/')
FIXTURE = r"""
window.__calls = [];
window.__mode = 'invalid';
window.__role = 'patient';
window.__profileComplete = false;
const realFetch = window.fetch;
window.fetch = async (url, options = {}) => {
  if (!String(url).startsWith('http://127.0.0.1:8000/api/v1')) return realFetch(url, options);
  const path = String(url).split('/api/v1')[1];
  const body = options.body ? JSON.parse(options.body) : null;
  window.__calls.push({path, body});
  const reply = (body, status = 200) => Promise.resolve(new Response(JSON.stringify(body), {status, headers: {'Content-Type':'application/json'}}));
  const user = {username:'synthetic@example.invalid', full_name:'Synthetic Account', role:window.__role, account_status:'active'};
  const auth = {access_token:'synthetic-browser-fixture-only',user};
  if (path === '/auth/login') {
    if (window.__mode === 'network') throw new TypeError('Failed to fetch');
    if (window.__mode === 'slow') await new Promise(r => setTimeout(r, 500));
    if (['valid','slow'].includes(window.__mode)) return reply(auth);
    return reply({detail:'Incorrect email/username or password'},401);
  }
  if (path === '/auth/register') {
    if (['field-mixed','field-delay'].includes(window.__mode)) {
      if (window.__mode === 'field-delay') await new Promise(r => setTimeout(r, 500));
      return reply({detail:[{loc:['body','linked_contacts',0,'phone'],msg:'Invalid phone number'},{loc:['body','email'],msg:'Email verification unavailable'},{loc:['body','future_field'],msg:'Additional review needed'}]},422);
    }
    if (window.__mode === 'field') return reply({detail:[{loc:['body','linked_contacts',0,'phone'],msg:'Invalid phone number'}]},422);
    if (window.__mode === 'duplicate') return reply({detail:'An account already exists for this email address'},409);
    return reply({message:'Synthetic preview only; no account was created.',patient_id:'SYNTHETIC-ONLY',contact_invitations:[]},201);
  }
  if (path === '/auth/invitations/accept') {
    if (window.__mode === 'field') return reply({detail:[{loc:['body','phone'],msg:'Invalid phone number'}]},422);
    if (window.__mode !== 'valid') return reply({detail:'Invitation link is invalid, expired, or already used'},400);
    return reply(auth);
  }
  if (path === '/auth/change-password') {
    if (window.__mode === 'password-fail') return reply({detail:'Current password is incorrect'},400);
    return reply({reauthenticate:true,message:'Password changed. Sign in again on all devices.'});
  }
  if (window.__mode === 'expired') return reply({detail:'Access denied'},401);
  if (window.__mode === 'deactivated') return reply({detail:'Access denied'},403);
  if (path === '/auth/me') return reply(user);
  if (path === '/patients') return reply([]);
  if (path === '/profile') return reply({...user,phone:'+12025550101',phone_state:'available',date_of_birth:window.__profileComplete ? '1960-01-01' : null,age:window.__profileComplete ? 66 : null,gender:window.__profileComplete ? 'female' : '',address:window.__profileComplete ? 'Synthetic address' : '',hospital_clinic:window.__profileComplete ? 'Synthetic clinic' : ''});
  if (path === '/profile/links') return reply({patients:[]});
  throw new Error('Unexpected API request in isolated fixture');
};
"""

def run():
    with socket.socket() as check:
        check.bind(('127.0.0.1', 9236))
    SHOTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='lifora_pr06_browser_') as temp:
        proc = subprocess.Popen([CHROME, '--headless=new', '--no-first-run', '--no-default-browser-check',
            '--disable-background-networking','--disable-sync','--disable-extensions',
            '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1',
            '--remote-debugging-port=9236', '--user-data-dir=' + temp, 'about:blank'],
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
                    with urlopen('http://127.0.0.1:9236/json',timeout=1) as response:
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
                assert 'exceptionDetails' not in result, 'Browser script failed'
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
            def layout():
                assert js("!document.querySelector('.auth-card-wide') || document.querySelector('.auth-card-wide').scrollHeight <= document.querySelector('.auth-card-wide').clientHeight + 1"), 'Internally clipped authentication card'
                assert js('document.documentElement.scrollWidth <= innerWidth'), 'Horizontal overflow'
                assert js("""[...document.querySelectorAll('input')].every(e=>{
                  const r=e.getBoundingClientRect();
                  return r.width>60 && r.left>=0 && r.right<=innerWidth+1 && e.labels.length>0;
                })"""), 'Unlabelled or clipped input'
            def shot(name):
                layout()
                SHOTS.joinpath(name+'.png').write_bytes(base64.b64decode(cdp('Page.captureScreenshot',{'captureBeyondViewport':True})['data']))
            def navigate(invite=False):
                cdp('Page.navigate',{'url':URL+('?invite='+'s'*40 if invite else '')})
                wait(lambda: js("!!document.querySelector('.pr06-auth')"))
            def reset(invite=False):
                js('localStorage.clear();sessionStorage.clear()')
                navigate(invite)
            def login():
                fill('input[autocomplete=username]','synthetic@example.invalid')
                fill('input[autocomplete=current-password]','Synthetic1234')
            def registration():
                click('New patient')
                fill('input[autocomplete=name]','Synthetic Patient')
                fill('input[autocomplete=email]','patient@example.invalid')
                fill('input[autocomplete=tel]','+12025550101')
                fill('input[autocomplete=new-password]','Synthetic1234')
                fill('.auth-form-grid .auth-field:last-child input','Synthetic1234')
            def accept():
                fill('input[autocomplete=tel]','+12025550101')
                fill('input[autocomplete=new-password]','Synthetic1234')
                fill('.auth-field:last-of-type input','Synthetic1234')
            count=0
            def passed(label):
                nonlocal count
                count+=1
                print('PASS:',label,flush=True)
            cdp('Page.enable')
            cdp('Page.addScriptToEvaluateOnNewDocument',{'source':FIXTURE})
            if os.getenv('LIFORA_PR06_REVIEW_ONLY') == '1':
                viewport(1440,900);navigate();registration()
                shot('desktop-registration')
                viewport(390,844);shot('mobile-registration');viewport(1440,900)
                assert js("parseFloat(getComputedStyle(document.querySelector('.linked-contact-section p.muted')).fontSize)>=12")
                passed('registration readability, desktop/mobile layout')
                fill('input[autocomplete=tel]','');submit()
                wait(lambda:present('patient phone number'))
                fill('input[autocomplete=name]','Edited Synthetic')
                assert present('patient phone number')
                fill('input[autocomplete=tel]','+12025550101')
                assert not present('patient phone number')
                fill('fieldset:first-child input','Synthetic Caregiver')
                fill('fieldset:first-child input[type=email]','caregiver@example.invalid')
                submit()
                wait(lambda:present('Enter the caregiver phone number'))
                fill('fieldset:first-child input[type=email]','caregiver2@example.invalid')
                assert present('Enter the caregiver phone number')
                fill('fieldset:first-child input[type=tel]','+12025550102')
                assert not present('Enter the caregiver phone number')
                fill('.auth-form-grid .auth-field:last-child input','Mismatch123')
                js("document.querySelector('.auth-form-grid .password-toggle').click()")
                shot('password-visibility-confirmation')
                assert present('passwords do not match')
                passed('local phone errors clear only on relevant edit; mismatch remains')
                fill('.auth-form-grid .auth-field:last-child input','Synthetic1234')
                js("window.__mode='field'");submit()
                wait(lambda:present('Enter a valid caregiver phone number with country code.'))
                shot('validation-error')
                fill('input[autocomplete=tel]','+12025550103')
                assert present('Enter a valid caregiver phone number')
                fill('fieldset:first-child input[type=tel]','+12025550104')
                assert not present('Enter a valid caregiver phone number')
                assert not present('Patient account created')
                passed('friendly caregiver backend error and scoped clearing without success')
                reset();registration()
                fill('fieldset:last-child input','Synthetic Doctor')
                fill('fieldset:last-child input[type=email]','doctor@example.invalid')
                fill('fieldset:last-child input[type=tel]','+12025550105')
                js("window.__mode='field-mixed'");submit()
                wait(lambda:present('Enter a valid doctor phone number with country code.'))
                assert js("__calls.find(c=>c.path==='/auth/register').body.linked_contacts[0].role==='doctor'")
                fill('fieldset:last-child input[type=tel]','+12025550106')
                assert not present('Enter a valid doctor phone number')
                assert present('Patient email address: Email verification unavailable')
                assert present('future_field: Additional review needed')
                passed('omitted contacts use submitted order; unrelated and unknown errors survive')
                js("window.__mode='field-delay'");submit()
                fill('fieldset:last-child input[type=tel]','+12025550107')
                wait(lambda:present('future_field: Additional review needed'))
                assert not present('Enter a valid doctor phone number')
                passed('pending-response phone error discarded only after that field was edited')
                reset(True);submit()
                wait(lambda:present('Enter your phone number with country code.'))
                fill('input[autocomplete=tel]','+12025550101')
                assert not present('Enter your phone number with country code.')
                accept();js("window.__mode='field'");submit()
                wait(lambda:present('Enter a valid phone number with country code.'))
                fill('input[autocomplete=tel]','+12025550108')
                assert not present('Enter a valid phone number with country code.')
                assert not js("localStorage.getItem('lifora_token')")
                passed('invitation phone errors clear without activation or validation-success claims')
                print(f'{count}/{count} focused review browser groups passed; mocked API only.',flush=True)
                return
            viewport(1440,900);navigate()
            shot('desktop-login')
            # Real keyboard Tab navigation and no split panel.
            cdp('Input.dispatchKeyEvent',{'type':'keyDown','key':'Tab','code':'Tab','windowsVirtualKeyCode':9})
            cdp('Input.dispatchKeyEvent',{'type':'keyUp','key':'Tab','code':'Tab','windowsVirtualKeyCode':9})
            assert js("document.activeElement.type === 'email'")
            assert js("!document.querySelector('.login-side')")
            passed('standalone login, labels and keyboard navigation')
            viewport(390,844);shot('mobile-login')
            viewport(1440,900);login();submit()
            wait(lambda: present('Incorrect email/username or password'))
            assert js("JSON.stringify(Object.keys(__calls.find(c=>c.path==='/auth/login').body).sort())")=='["password","username"]'
            assert not js("localStorage.getItem('lifora_token')")
            passed('login payload and invalid-credential feedback')
            js("window.__mode='network'");submit()
            wait(lambda:present('Unable to reach the Lifora service'))
            passed('network failure feedback')
            js("window.__mode='slow';window.__calls=[]")
            submit();submit()
            wait(lambda:js("!!document.querySelector('.app-shell')"))
            assert js("__calls.filter(c=>c.path==='/auth/login').length")==1
            wait(lambda:present('Complete your profile'))
            click('Complete my profile')
            wait(lambda:present('Personal information'))
            assert present('Date of birth') and present('Age') and present('Gender') and present('Address')
            passed('duplicate submission lock and authorized profile guidance')
            # Failed password changes retain session; confirmation is a backend field here.
            fill('input[autocomplete=current-password]','SyntheticOld123')
            fill('input[autocomplete=new-password]','SyntheticNew123')
            fill('.security-form label:nth-of-type(3) input','Mismatch123')
            submit('.security-form')
            wait(lambda:present('passwords do not match'))
            assert js("__calls.filter(c=>c.path==='/auth/change-password').length")==0
            fill('.security-form label:nth-of-type(3) input','SyntheticNew123')
            js("window.__mode='password-fail'");submit('.security-form')
            wait(lambda:present('Current password is incorrect'))
            assert js("!!localStorage.getItem('lifora_token')")
            js("window.__mode='valid'");submit('.security-form')
            wait(lambda:js("!!document.querySelector('.pr06-auth')"))
            assert not js("localStorage.getItem('lifora_token')")
            assert present('Password changed')
            assert js("JSON.stringify(Object.keys(__calls.filter(c=>c.path==='/auth/change-password').at(-1).body).sort())")=='["confirm_password","current_password","new_password"]'
            passed('password failure, mismatch, exact payload and reauthentication')
            reset();registration();shot('desktop-registration')
            viewport(390,844);shot('mobile-registration');viewport(1440,900)
            fill('input[autocomplete=tel]','');submit()
            wait(lambda:present('patient phone number'))
            assert js("__calls.filter(c=>c.path==='/auth/register').length")==0
            fill('input[autocomplete=tel]','+12025550101')
            fill('fieldset:first-child input','Synthetic Caregiver')
            fill('fieldset:first-child input[type=email]','caregiver@example.invalid')
            submit()
            wait(lambda:present('caregiver phone number'))
            assert js("__calls.filter(c=>c.path==='/auth/register').length")==0
            passed('required patient and selected linked-contact phone validation')
            fill('fieldset:first-child input[type=tel]','+12025550102')
            fill('.auth-form-grid .auth-field:last-child input','Mismatch123')
            js("document.querySelector('.auth-form-grid .password-toggle').click()")
            assert js("document.querySelector('.auth-form-grid .auth-field input').type==='text'")
            assert js("document.querySelector('.auth-form-grid .password-toggle').getAttribute('aria-pressed')==='true'")
            shot('password-visibility-confirmation')
            submit()
            assert js("__calls.filter(c=>c.path==='/auth/register').length")==0
            passed('password visibility and live confirmation feedback')
            fill('.auth-form-grid .auth-field:last-child input','Synthetic1234')
            js("window.__mode='field'");submit()
            wait(lambda:present('Enter a valid caregiver phone number with country code.'))
            shot('validation-error')
            js("window.__mode='duplicate'");submit()
            wait(lambda:present('An account already exists'))
            passed('backend nested field and duplicate account errors')
            js("window.__mode='valid'");submit()
            wait(lambda:present('Patient account created'))
            assert js("JSON.stringify(Object.keys(__calls.filter(c=>c.path==='/auth/register').at(-1).body).sort())")=='["email","full_name","linked_contacts","password","phone"]'
            assert js("__calls.filter(c=>c.path==='/auth/register').at(-1).body.linked_contacts[0].phone")=='+12025550102'
            assert present('Each linked account holder completes their own profile')
            passed('registration payload and post-registration profile guidance')
            reset(True);shot('invitation-acceptance')
            submit()
            wait(lambda:present('Enter your phone number'))
            assert js("__calls.filter(c=>c.path==='/auth/invitations/accept').length")==0
            accept();submit()
            wait(lambda:present('invalid, expired, or already used'))
            assert not js("localStorage.getItem('lifora_token')")
            passed('invitation phone and invalid/expired/used feedback')
            js("window.__mode='valid';window.__role='doctor'");submit()
            wait(lambda:js("!!document.querySelector('.app-shell')"))
            assert js("location.search")=='' # No invitation in URL after activation.
            assert js("JSON.stringify(Object.keys(__calls.find(c=>c.path==='/auth/invitations/accept').body).sort())")=='["password","phone","token"]'
            wait(lambda:present('hospital or clinic'))
            passed('invitation contract, activation callback and doctor completion guidance')
            # Existing backend-status-driven access rejection in the actual client/session.
            for mode in ['expired','deactivated']:
                js("window.__mode="+json.dumps(mode))
                click('Complete my profile')
                wait(lambda:js("!!document.querySelector('.pr06-auth')"))
                assert not js("localStorage.getItem('lifora_token')")
                assert present('session expired or access changed')
                if mode=='expired':
                    js("window.__mode='valid'");login();submit()
                    wait(lambda:present('Complete your profile'))
            passed('expired and deactivated session cleanup')
            reset();js("window.__mode='valid';window.__role='technician'");login();submit()
            wait(lambda:present('Personal information'))
            assert not js("[...document.querySelectorAll('.nav-item')].some(b=>b.textContent.includes('Medical reports'))")
            click('Sign out')
            wait(lambda:js("!!document.querySelector('.pr06-auth')"))
            assert not js("localStorage.getItem('lifora_token')")
            passed('backend role controls and logout')
            reset();js("window.__mode='valid';window.__profileComplete=true");login();submit()
            wait(lambda:js("__calls.some(c=>c.path==='/profile')"))
            time.sleep(.2)
            assert not present('Complete your profile')
            passed('complete profiles receive no completion prompt')
            print(f'{count}/{count} browser groups passed; mocked API only; no real accounts or backend acceptance.',flush=True)
        finally:
            if ws: ws.close()
            proc.terminate()
            proc.wait(timeout=15)

if __name__ == '__main__':
    run()
