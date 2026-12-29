"""PR11 synthetic mocked browser checks, reusing PR08 CDP helpers and fixtures.
No backend authorization or database acceptance is claimed.
"""
import base64, json, os, socket, subprocess, tempfile, time
from pathlib import Path
from urllib.request import urlopen
import websocket
from family_browser import FIXTURE as FAMILY_FIXTURE
ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / 'docs/pr11-screenshots'
CHROME = os.getenv('LIFORA_TEST_CHROME', r'C:/Program Files/Google/Chrome/Application/chrome.exe')
URL = os.getenv('LIFORA_TEST_FRONTEND_URL', 'http://127.0.0.1:5192/')
FIXTURE = FAMILY_FIXTURE + (Path(__file__).with_name('doctor_browser_fixture.js')).read_text(encoding='utf-8-sig')
def run():
    with socket.socket() as check:
        check.bind(('127.0.0.1', 9241))
    SHOTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='lifora_pr11_browser_') as temp:
        proc = subprocess.Popen([CHROME, '--headless=new', '--no-first-run', '--no-default-browser-check',
            '--disable-background-networking','--disable-sync','--disable-extensions',
            '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1',
            '--remote-debugging-port=9241', '--user-data-dir=' + temp, 'about:blank'],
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
                    with urlopen('http://127.0.0.1:9241/json',timeout=1) as response:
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
                js("(()=>{const e=document.querySelector("+json.dumps(selector)+");Object.getOwnPropertyDescriptor(e.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype,'value').set.call(e,"+json.dumps(value)+");e.dispatchEvent(new Event('input',{bubbles:true}));})()")
            def submit(selector='form'):
                js("document.querySelector("+json.dumps(selector)+").dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))")
            def viewport(width,height):
                cdp('Emulation.setDeviceMetricsOverride',{'width':width,'height':height,'deviceScaleFactor':1,'mobile':width<600})
                js('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
                time.sleep(.15)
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
                assert js("document.querySelector('.pr07-main').getBoundingClientRect().width >= innerWidth - (innerWidth<=760 ? 1 : 260)"), 'Main content compressed'
                assert js("[...document.querySelectorAll('.clinical-card,.clinical-trend')].filter(e=>e.getClientRects().length).every(e=>e.getBoundingClientRect().width>=200)"), 'Clinical card compressed'
                assert js("[...document.querySelectorAll('.pr07-header button')].every(e=>{const r=e.getBoundingClientRect();return !r.width || (r.left>=0&&r.right<=innerWidth+1&&r.height>=44)})"), 'Header control clipped'

            def details(text):
                js("[...document.querySelectorAll('summary')].find(e=>e.textContent==="+json.dumps(text)+").parentElement.open=true")
            def medcalls():
                return js("__familyCalls.filter(c=>c.method==='POST'&&c.path.includes('/medication-records/'))")
            if os.getenv('LIFORA_DOCTOR_CAPTURE_ONLY'):
                viewport(1440,900);navigate();account('doctor');wait(lambda:present('Recorded minimum 71'));js('__familyHistory=true')
                nav('symptoms');wait(lambda:present('Recurrent knee pain'));click('View Recurrent knee pain history');wait(lambda:present('Latest score: 0'))
                js("document.querySelector('.clinical-detail').scrollIntoView({block:'start'})");shot('symptom-history-mocked')
                print('Refreshed synthetic symptom-history detail screenshot; no additional suite claimed.',flush=True)
                return
            viewport(1440,900);navigate();account('doctor');wait(lambda:present('Recorded minimum 71'))
            assert js("document.querySelectorAll('.clinical-portal').length")==1
            assert js("[...document.querySelector('#patient-select').options].map(o=>o.value).filter(Boolean)")==['A','B']
            fill('input[type=search]','patient B');assert not js("[...document.querySelectorAll('section.panel ul button')].some(b=>b.textContent.includes('patient A'))")
            fill('input[type=search]','');assert present('Unavailable') and not present('Add a reading')
            for width in [360,390,768,1440]:
                viewport(width,844 if width<768 else 900);shot('overview-'+str(width)+'-mocked')
            viewport(390,844);js("document.querySelector('.mobile-menu').click()")
            wait(lambda:js("document.querySelector('.pr07-sidebar').getAttribute('aria-modal')==='true'"));shot('drawer-390-mocked');press('Escape','Escape',27)
            viewport(1440,900);passed('assigned search, single dashboard, missing readings and four responsive widths')
            nav('symptoms');wait(lambda:present('View Knee pain history'));click('View Knee pain history')
            wait(lambda:present('Reported scores: 0'))
            assert present('Newly reported pain score: Not recorded') and not present('Report a symptom or pain')
            assert not js("document.querySelector('.clinical-symptoms form')")
            passed('sidebar structured symptoms, pain history and no caregiver commands')
            js('__familyHistory=true');click('Readings and trends');click('Symptoms and pain');wait(lambda:present('Recurrent knee pain'))
            assert present('Resolved knee pain') and present('Seasonal fever')
            click('View Recurrent knee pain history');wait(lambda:present('Reported scores: 1'))
            assert present('Latest score: 0') and present('walking') and present('rest')
            shot('symptom-history-mocked');js('__familyHistory=false')
            click('Personalized monitoring');wait(lambda:present('View Blood pressure measurements'));click('View Blood pressure measurements')
            wait(lambda:present('Backend schedule: due'));assert not present('Record measurement')
            details('Create monitoring configuration')
            for name,value in [('parameter_name','Synthetic Weight'),('monitoring_reason','Synthetic plan'),('c0_unit','kg'),('effective_date','2026-12-28'),('c0_range_lower','0')]:fill('input[name='+name+']',value)
            viewport(360,844);js("document.querySelector('input[name=parameter_name]').scrollIntoView()")
            shot('monitoring-create-360-mocked');viewport(1440,900);js('window.scrollTo(0,0)')
            click('Create configuration');wait(lambda:present('View Synthetic Weight measurements'))
            assert js("__docCalls.find(c=>c.method==='POST'&&c.path.endsWith('/monitoring-configurations')).body.configuration.components[0].reference_range.lower")==0
            details('Update monitoring configuration');fill('form:has(input[value="Blood pressure"]) input[name=monitoring_reason]','Changed synthetic plan')
            js("__docMode='lost';document.querySelector('form:has(input[value=\"Blood pressure\"])').requestSubmit()")
            wait(lambda:present('Retry identical request'));click('Retry identical request');wait(lambda:present('Version 3'))
            calls=js("__docCalls.filter(c=>c.method==='PUT')");assert len(calls)==2 and calls[0]['key']==calls[1]['key'] and calls[0]['body']==calls[1]['body']
            click('Deactivate configuration');wait(lambda:present('View Glucose measurements') and not present('View Blood pressure measurements'))
            select('.clinical-monitoring>label select','inactive');wait(lambda:present('Activate configuration'));click('Activate configuration')
            wait(lambda:present('No inactive monitoring configurations recorded'));select('.clinical-monitoring>label select','active');wait(lambda:present('View Blood pressure measurements'))
            click('Configuration version history');wait(lambda:present('Version 5 - update'))
            passed('monitoring create/update PUT retry, lifecycle, history, backend schedules and no measurement entry')
            nav('history');wait(lambda:present('Synthetic own private note'));assert not present('OTHER DOCTOR PRIVATE') and not present('Send clarification')
            details('Review condition');select('select[name=action]','request_clarification');fill('form:has(select[name=action]) input[name=reason]','Please clarify synthetic history')
            js("document.querySelector('select[name=action]').closest('form').requestSubmit()")
            wait(lambda:present('Needs clarification'));click('Review history for Reported hypertension');wait(lambda:present('Please clarify synthetic history'))
            js("condition.verification_status='pending_review';docHistory=[{version:condition.version,action:'clarification_response',reason:'Synthetic patient clarification response',snapshot:condition}]")
            click('Readings and trends');click('Conditions and notes');wait(lambda:present('Review condition'));click('Review history for Reported hypertension');wait(lambda:present('Synthetic patient clarification response'))
            details('Review condition');select('select[name=action]','correct');fill('form:has(select[name=action]) input[name=name]','Corrected synthetic condition');fill('form:has(select[name=action]) input[name=reason]','Synthetic correction')
            js("document.querySelector('select[name=action]').closest('form').requestSubmit()")
            wait(lambda:present('Doctor-confirmed diagnosis'));details('Change clinical status');select('.clinical-card select[name=clinical_status]','active');fill('.clinical-card form:has(select[name=clinical_status]) input[name=reason]','Reviewed clinical status')
            js("document.querySelector('.clinical-card select[name=clinical_status]').closest('form').requestSubmit()")
            wait(lambda:present('Clinical status: active'))
            details('Review condition');select('select[name=action]','reject');fill('form:has(select[name=action]) input[name=reason]','Synthetic rejection')
            js("document.querySelector('select[name=action]').closest('form').requestSubmit()")
            wait(lambda:present('Rejected by doctor'))
            js("condition.verification_status='pending_review'");click('Readings and trends');click('Conditions and notes');wait(lambda:present('Review condition'))
            details('Review condition');select('select[name=action]','confirm');js("document.querySelector('select[name=action]').closest('form').requestSubmit()")
            wait(lambda:present('Doctor-confirmed diagnosis'))
            details('Create independent diagnosis');fill('form:has(button) input[name=name]','Independent synthetic diagnosis')
            fill('form:has(select[name=clinical_status]) input[name=reason]','Independent review')
            click('Create diagnosis');wait(lambda:present('Independent synthetic diagnosis'))
            passed('clarification request/response history, correction, clinical status and independent diagnosis')
            details('Create clinical note');fill('textarea[name=text]','Synthetic new private note');assert js("document.querySelector('select[name=visibility]').value")=='author_only'
            click('Save clinical note');wait(lambda:present('Synthetic new private note'))
            assert js("[...document.querySelectorAll('.clinical-card')].find(e=>e.innerText.includes('Synthetic team note')).querySelector('form')===null")
            details('Amend your note');fill('form:has(input[name=reason]) textarea[name=text]','Synthetic amended private note');fill('form:has(textarea[name=text]) input[name=reason]','Amendment reason')
            js("[...document.querySelectorAll('form')].find(f=>f.querySelector('input[name=reason]')&&f.querySelector('textarea[name=text]')).requestSubmit()")
            wait(lambda:present('Synthetic amended private note'));assert js("__docCalls.filter(c=>c.path.endsWith('/amendments')).at(-1).body.visibility")=='author_only'
            js("document.querySelector('.clinical-stack>section:last-child').scrollIntoView()")
            shot('clinical-notes-mocked');passed('private default, author-only amendment controls and immutable note visibility')
            click('Medications');wait(lambda:present('Create prescription'));assert not present('Add personal medication') and not present('Update personal record')
            details('Create prescription')
            for name,value in [('name','Synthetic new prescription'),('form','tablet'),('dose','1'),('dose_unit','tablet'),('route','oral'),('start_date','2026-12-28'),('prescription_source','Synthetic clinic')]:fill('input[name='+name+']',value)
            viewport(390,844);js("document.querySelector('input[name=name]').scrollIntoView()")
            shot('prescription-create-390-mocked');viewport(1440,900);js('window.scrollTo(0,0)')
            js("__docMode='hold';const f=document.querySelector('input[name=prescription_source]').closest('form');f.requestSubmit();f.requestSubmit()")
            wait(lambda:js('__docPending.length===1'));assert js("__docCalls.filter(c=>c.path.endsWith('/prescriptions')&&c.method==='POST').length")==1
            js('__docPending.splice(0).forEach(f=>f())');wait(lambda:present('Synthetic new prescription'))
            details('Update prescription');fill('form:has(input[readonly]) input[name=reason]','Synthetic update')
            assert js("document.querySelector('form:has(input[readonly]) input[name=start_date]').readOnly")
            js("__docMode='conflict';document.querySelector('form:has(input[readonly])').requestSubmit()")
            wait(lambda:present('Record conflict'));wait(lambda:present('Version 2'));assert not present('Retry identical request')
            details('Update prescription');fill('form:has(input[readonly]) input[name=reason]','Reviewed latest version');fill('form:has(input[readonly]) input[name=dose]','2')
            js("document.querySelector('form:has(input[readonly])').requestSubmit()")
            wait(lambda:present('Version 3'));assert js("__docCalls.filter(c=>c.path.endsWith('/updates')).at(-1).body.expected_version")==2
            details('Close prescription');fill('form:has(select[name=status]) input[name=reason]','Synthetic closure');js("document.querySelector('select[name=status]').closest('form').requestSubmit()")
            wait(lambda:present('discontinued'));click('Schedule and history for Synthetic personal tablet');wait(lambda:present('Not recorded: 2'))
            assert present('Missed: 0') and not present('Record adherence') and not present('Record PRN')
            passed('prescription create/duplicate lock, conflict review, versioned update/closure and read-only personal/adherence')
            click('Alerts and notifications');wait(lambda:present('Your unread notifications: 1'))
            click('Details and notification actions');wait(lambda:present('Save notification state'))
            select('select[name=action]','acknowledge');js("document.querySelector('select[name=action]').closest('form').requestSubmit()")
            wait(lambda:present('Your unread notifications: 0'));assert present('Clinical lifecycle: open')
            click('Notification inbox');wait(lambda:present('Your notification: acknowledged'))
            details('Your notification preferences');js("document.querySelector('input[name=in_app]').click();document.querySelector('input[name=in_app]').closest('form').requestSubmit()")
            wait(lambda:js("__clinicalCalls.some(c=>c.path==='/notification-preferences'&&c.method==='POST')"))
            nav('emergency');wait(lambda:present('Synthetic emergency contact'))
            assert not js("!!document.querySelector('.contact-editor input')") and not present('Resolve after verification')
            passed('own notification receipts/preferences and read-only emergency contacts')
            nav('ai');wait(lambda:present('Explain locally'));fill('textarea[name=question]','Explain recorded evidence');click('Explain locally')
            wait(lambda:present('Synthetic local summary'));assert present('C1') and present('partial evidence')
            assert js("document.querySelectorAll('.clinical-ai').length")==1
            js("document.querySelector('.clinical-ai').scrollIntoView({block:'end'})");shot('ai-evidence-mocked');assert js("__clinicalCalls.filter(c=>c.path.endsWith('/explanations')).every(c=>c.body.mode==='local')")
            nav('reports');wait(lambda:present('Incomplete report coverage'));wait(lambda:present('Synthetic-A.pdf'))
            click('Retry processing');wait(lambda:present('Processing queued again'))
            js("(()=>{const dt=new DataTransfer();dt.items.add(new File(['%PDF-1.4 Synthetic'],'synthetic.pdf',{type:'application/pdf'}));const e=document.querySelector('input[type=file]');e.files=dt.files;e.dispatchEvent(new Event('change',{bubbles:true}));})()")
            click('Upload report');wait(lambda:present('Synthetic upload fixture accepted'))
            click('View');wait(lambda:js("!!document.querySelector('.report-viewer iframe')"));click('Close viewer')
            cdp('Browser.setDownloadBehavior',{'behavior':'deny'});click('Download');wait(lambda:js("__requests.some(r=>r.path.endsWith('/download'))"))
            passed('single local AI with citations and authorized report upload/retry/view/download/evidence')
            click('View');wait(lambda:js("!!document.querySelector('.report-viewer iframe')"))
            select('#patient-select','B');wait(lambda:present('Synthetic-B.pdf'))
            assert not present('Synthetic-A.pdf') and not js("!!document.querySelector('.report-viewer iframe')") and js('__revoked')>0
            nav('overview');wait(lambda:present('Recorded health readings'));click('Personalized monitoring')
            wait(lambda:present('View Blood pressure measurements'));assert not present('Glucose')
            passed('report blob disposal and second linked patient without diabetes monitoring')
            account('doctor');wait(lambda:present('Recorded health readings'));js("__delay='symptom-episodes'")
            nav('symptoms');wait(lambda:present('Loading symptom episodes'));select('#patient-select','B')
            wait(lambda:present('Patient B cold'));js("__pending.forEach(p=>p.resolve(new Response(JSON.stringify([{...episode,name:'STALE DOCTOR'}]))));__pending=[]")
            time.sleep(.2);assert not present('STALE DOCTOR') and not present('Knee pain')
            account('doctor');nav('ai');wait(lambda:present('Explain locally'));fill('textarea[name=question]','Private synthetic draft')
            js("__delay='/ai/'");click('Explain locally');wait(lambda:js('__pending.length>0'));select('#patient-select','B')
            wait(lambda:js("document.querySelector('#patient-select')?.value==='B'"))
            js("__pending.forEach(p=>p.resolve(new Response(JSON.stringify({answer:{summary:'STALE AI',citations:[]},context:{sources:[]}}),{headers:{'Content-Type':'application/json'}})))")
            time.sleep(.3);assert not present('STALE AI');assert js("document.querySelector('textarea[name=question]')?.value || ''")!='Private synthetic draft'
            passed('patient switching rejects late records and AI and clears protected draft')
            account('doctor');nav('history');wait(lambda:present('Synthetic own private note'));details('Create clinical note');fill('textarea[name=text]','PRIVATE DOCTOR DRAFT')
            js("__docMode='hold'");click('Save clinical note');wait(lambda:js('__docPending.length===1'));select('#patient-select','B')
            wait(lambda:js("document.querySelector('#patient-select')?.value==='B'"));js('__docPending.splice(0).forEach(f=>f())');time.sleep(.2)
            assert not present('PRIVATE DOCTOR DRAFT') and not present('Synthetic own private note')
            assert js("document.querySelector('textarea[name=text]')?.value || ''")!='PRIVATE DOCTOR DRAFT'
            assert js("__docCalls.filter(c=>c.path.startsWith('/patients/')).every(c=>c.bearer&&c.cache==='no-store')")
            assert js("Object.values(localStorage).every(v=>!v.includes('PRIVATE DOCTOR DRAFT'))")
            select('#patient-select','A');wait(lambda:present('Synthetic own private note'));assert js("document.querySelector('textarea[name=text]')?.value || ''")==''
            passed('pending Doctor command and protected form disposal on patient switching; no clinical localStorage')
            account('doctor');wait(lambda:present('Recorded health readings'));js("__denied='symptom-episodes'");nav('symptoms')
            wait(lambda:not js("!!document.querySelector('.clinical-portal')"));assert js("!!localStorage.getItem('lifora_token')")
            js("sessionStorage.setItem('clinical_scenario','expired')");cdp('Page.navigate',{'url':URL+'?expired=1'})
            wait(lambda:js("!!document.querySelector('.pr06-auth')"));assert not js("localStorage.getItem('lifora_token')")
            passed('403 patient scope clearing and 401 session clearing')
            js("sessionStorage.setItem('clinical_scenario','A')")
            account('patient');wait(lambda:present('Recorded health readings'));assert not js("!!document.querySelector('#patient-select')")
            click('Medications');wait(lambda:present('Add personal medication'));assert not present('Record adherence')
            account('caregiver');wait(lambda:present('Recorded health readings'));assert present('Add a reading')
            assert js("document.querySelectorAll('.clinical-portal').length")==1
            nav('symptoms');wait(lambda:present('Report a symptom or pain'))
            nav('ai');wait(lambda:present('Explain locally'));assert js("document.querySelectorAll('.clinical-ai').length")==1
            passed('focused Patient medication/identity and Caregiver routing/entry/AI regression')
            account('family_member');nav('history');wait(lambda:present('Synthetic team-shared note'));click('Review history for Reported hypertension');wait(lambda:present('Synthetic review'));assert not present('Create clinical note') and not present('Review condition')
            click('Medications');wait(lambda:present('Add personal medication'));assert not present('Create prescription')
            passed('Family shared records and personal-only medication controls regression')
            account('doctor');nav('security');wait(lambda:present('Personal information'))
            js("document.querySelector('.header-logout').click()");wait(lambda:js("!!document.querySelector('.pr06-auth')"))
            assert not js("localStorage.getItem('lifora_token')")
            passed('profile navigation and logout')
            print(f'{count}/{count} PR11 mocked browser groups passed; real backend acceptance pending PR20.',flush=True)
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
