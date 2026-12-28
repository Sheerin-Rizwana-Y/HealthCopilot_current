"""PR10 synthetic mocked browser checks, reusing PR08 CDP helpers and fixtures.
No backend authorization or database acceptance is claimed.
"""
import base64, json, os, socket, subprocess, tempfile, time
from pathlib import Path
from urllib.request import urlopen
import websocket
from patient_browser import FIXTURE as PATIENT_FIXTURE
ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / 'docs/pr10-screenshots'
CHROME = os.getenv('LIFORA_TEST_CHROME', r'C:/Program Files/Google/Chrome/Application/chrome.exe')
URL = os.getenv('LIFORA_TEST_FRONTEND_URL', 'http://127.0.0.1:5191/')
FIXTURE = PATIENT_FIXTURE + r"""
window.__familyHistory=false;window.__familyCalls=[];window.__familyMode='';window.__familyPending=[];window.confirm=()=>true;
const familyFetch=window.fetch, familyReplay=new Map();
const notes=[{note_id:'team',visibility:'care_team',text:'Synthetic team-shared note',category:'follow_up',version:1,created_at:stamp}, {note_id:'private',visibility:'author_only',text:'PRIVATE AUTHOR NOTE'}, {note_id:'patient',visibility:'patient',text:'PRIVATE PATIENT NOTE'}];
window.fetch=async(url,options={})=>{
 const path=String(url).split('/api/v1')[1]||'',method=options.method||'GET';
 const reply=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json'}});
 const body=typeof options.body==='string'?JSON.parse(options.body):null;
 if(path)__familyCalls.push({path,method,body,key:options.headers?.['Idempotency-Key'],bearer:!!options.headers?.Authorization,cache:options.cache});
 if(__familyHistory && path.startsWith('/patients/A/')){
  if(path.includes('/symptom-episodes?'))return reply([{...episode,name:'Resolved knee pain',status:'resolved',resolved_at:stamp},{...episode,episode_id:'d'.repeat(32),name:'Recurrent knee pain',status:'recurrent',previous_episode_id:episodeId,pain_score:0,pain_triggers:['walking'],relieving_factors:['rest']},{...episode,episode_id:'e'.repeat(32),name:'Seasonal fever',category:'fever',body_location:null,side:'not_applicable',occurrence_pattern:'temporary'}]);
  if(path.includes('/observations?'))return reply([{observation_id:'synthetic-observation',kind:'progress',version:2,recorded_at:stamp,reported_fields:['pain_score'],pain_score:0,status:'recurrent'}]);
  if(path.includes('/pain-summaries/'))return reply({score_count:1,latest_score:0,latest_score_at:stamp,score_history:[{recorded_at:stamp,pain_score:0}]});
 }
 if(path.includes('/clinical-notes') && __role==='family_member')return reply(path.includes('/history')?[{version:1,snapshot:notes[0]}]:notes.filter(n=>n.visibility==='care_team'));
 if(path.endsWith('/emergency-contacts'))return reply([{contact_id:'synthetic-contact',name:'Synthetic emergency contact',relationship:'family',phone:'Synthetic phone withheld'}]);
 if(path.startsWith('/patients/B/') && /monitoring-configurations\?|symptom-episodes\?/.test(path)){
  if(path.includes('monitoring'))return reply([{...configuration(),patient_id:'B'}]);
  return reply([{...episode,patient_id:'B',name:'Patient B cold',category:'respiratory',occurrence_pattern:'temporary'}]);
 }
 if(method==='POST' && path.includes('/medication-records/')){
  const key=options.headers?.['Idempotency-Key'];
  if(__familyMode==='conflict'){__familyMode='';medication.version++;return reply({detail:'Version conflict'},409);}
  if(familyReplay.has(key))return reply(familyReplay.get(key));
  const response=await familyFetch(url,options),result=await response.clone().json();familyReplay.set(key,result);
  if(__familyMode==='lost'){__familyMode='';throw new TypeError('Synthetic lost reply after persistence');}
  if(__familyMode==='hold'){__familyMode='';return new Promise(resolve=>__familyPending.push(()=>resolve(reply(result))));}
  return response;
 }
 return familyFetch(url,options);
};
"""
def run():
    with socket.socket() as check:
        check.bind(('127.0.0.1', 9240))
    SHOTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='lifora_pr10_browser_') as temp:
        proc = subprocess.Popen([CHROME, '--headless=new', '--no-first-run', '--no-default-browser-check',
            '--disable-background-networking','--disable-sync','--disable-extensions',
            '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1',
            '--remote-debugging-port=9240', '--user-data-dir=' + temp, 'about:blank'],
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
                    with urlopen('http://127.0.0.1:9240/json',timeout=1) as response:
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
            if os.getenv('LIFORA_FAMILY_DETAIL_ONLY'):
                viewport(1440,900);navigate();account('family_member');wait(lambda:present('Recorded minimum 71'))
                viewport(390,844);js("document.querySelector('.clinical-trend').scrollIntoView()")
                shot('trends-390-mocked');viewport(1440,900);js('window.scrollTo(0,0)')
                nav('history');wait(lambda:present('Synthetic team-shared note'))
                js("document.querySelector('.clinical-stack>section:last-child').scrollIntoView({block:'end'})")
                shot('conditions-notes-mocked');js('window.scrollTo(0,0)')
                js('__familyHistory=true');nav('symptoms');wait(lambda:present('Recurrent knee pain'));click('View Recurrent knee pain history')
                wait(lambda:present('Reported scores: 1'));js("document.querySelector('.clinical-detail').scrollIntoView()")
                shot('symptom-history-mocked');js('window.scrollTo(0,0)')
                nav('ai');wait(lambda:present('Explain locally'));fill('textarea[name=question]','Explain recorded evidence');click('Explain locally')
                wait(lambda:present('Synthetic local summary'));js("document.querySelector('.clinical-ai details').open=true;document.querySelector('.clinical-ai details').scrollIntoView({block:'end'})")
                shot('ai-evidence-mocked');js('window.scrollTo(0,0)')
                nav('overview');click('Medications');wait(lambda:present('Add personal medication'));details('Add personal medication')
                fill('input[name=name]','PRIVATE UNSAVED FAMILY DRAFT');select('#patient-select','B')
                wait(lambda:js("document.querySelector('#patient-select')?.value==='B'"))
                select('#patient-select','A');wait(lambda:present('Recorded health readings'));click('Medications');wait(lambda:present('Add personal medication'))
                assert js("document.querySelector('input[name=name]').value")==''
                assert js("__familyCalls.filter(c=>c.path.startsWith('/patients/')).every(c=>c.bearer&&c.cache==='no-store')")
                assert js("Object.values(localStorage).every(v=>!v.includes('PRIVATE UNSAVED')&&!v.includes('Synthetic team-shared'))")
                print('PASS: protected medication draft disposal, bearer/no-store and no clinical localStorage; four detail captures refreshed.',flush=True)
                return
            viewport(1440,900);navigate();account('family_member')
            wait(lambda:present('Recorded minimum 71'))
            assert js("document.querySelectorAll('.clinical-portal').length")==1
            assert js("[...document.querySelector('#patient-select').options].map(o=>o.value).filter(Boolean)")==['A','B']
            assert present('Unavailable') and not present('Add a reading') and not present('Optional cloud model')
            for width in [360,390,768,1440]:
                viewport(width,844 if width<768 else 900);time.sleep(.2);shot('overview-'+str(width)+'-mocked')
            viewport(390,844);js("document.querySelector('.mobile-menu').click()")
            wait(lambda:js("document.querySelector('.pr07-sidebar').getAttribute('aria-modal')==='true'"))
            shot('drawer-390-mocked');press('Escape','Escape',27)
            assert js("document.activeElement.className")=='mobile-menu'
            viewport(1440,900)
            passed('linked selector, single overview, missing readings and responsive drawer at four widths')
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
            click('Personalized monitoring');wait(lambda:present('View Blood pressure measurements'))
            assert present('Glucose');click('View Blood pressure measurements');wait(lambda:present('Backend schedule: due'))
            assert present('Systolic (mmHg)') and not present('Record measurement')
            nav('history');wait(lambda:present('Synthetic team-shared note'))
            assert not present('PRIVATE AUTHOR NOTE') and not present('PRIVATE PATIENT NOTE')
            assert not present('Report a condition') and not present('Send clarification')
            shot('conditions-notes-mocked');passed('configured monitoring and backend-filtered care-team notes; no clinical mutation controls')
            click('Medications');wait(lambda:present('Synthetic prescription'))
            assert js("[...document.querySelectorAll('.clinical-medications>.clinical-card')].filter(e=>e.innerText.includes('Synthetic prescription')).every(e=>!e.innerText.includes('Update personal record'))")
            click('Schedule and history for Synthetic personal tablet');wait(lambda:present('Not recorded: 2'))
            assert present('Missed: 0') and not present('Record adherence') and not present('Record PRN')
            details('Add personal medication')
            for name,value in [('name','Synthetic family medication'),('form','tablet'),('dose','1'),('dose_unit','tablet'),('route','oral'),('start_date','2026-12-01')]: fill('details input[name='+name+']',value)
            viewport(360,844);js("document.querySelector('input[name=name]').scrollIntoView()")
            shot('medication-form-360-mocked');viewport(1440,900);js('window.scrollTo(0,0)')
            js("__familyMode='lost';document.querySelector('input[name=name]').closest('form').requestSubmit()")
            wait(lambda:present('Retry identical request'));click('Retry identical request');wait(lambda:present('Synthetic family medication'))
            c=medcalls();assert len(c)==2 and c[0]['key']==c[1]['key'] and c[0]['body']==c[1]['body']
            details('Update personal record');fill('input[name=reason]','Synthetic update')
            js("__familyMode='hold';const f=document.querySelector('input[name=reason]').closest('form');f.requestSubmit();f.requestSubmit()")
            wait(lambda:js('__familyPending.length===1'));assert len(medcalls())==3
            js('__familyPending.splice(0).forEach(f=>f())');wait(lambda:present('Version 2'))
            assert medcalls()[-1]['body']['expected_version']==1 and medcalls()[-1]['key']!=c[0]['key']
            passed('personal create/update, lost-reply identical retry, duplicate lock and prescription/adherence restrictions')
            details('Update personal record');fill('input[name=reason]','Synthetic conflicting update')
            js("__familyMode='conflict';document.querySelector('input[name=reason]').closest('form').requestSubmit()")
            wait(lambda:present('Record conflict'));wait(lambda:present('Version 3'))
            assert not present('Retry identical request')
            details('Close personal record');fill('form:has(select[name=status]) input[name=reason]','Synthetic completed course')
            js("document.querySelector('select[name=status]').closest('form').requestSubmit()")
            wait(lambda:present('completed'));assert medcalls()[-1]['body']['expected_version']==3
            passed('409 refresh and explicit new action; versioned personal lifecycle')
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
            shot('ai-evidence-mocked');assert js("__clinicalCalls.filter(c=>c.path.endsWith('/explanations')).every(c=>c.body.mode==='local')")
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
            account('family_member');wait(lambda:present('Recorded health readings'));js("__delay='symptom-episodes'")
            nav('symptoms');wait(lambda:present('Loading symptom episodes'));select('#patient-select','B')
            wait(lambda:present('Patient B cold'));js("__pending.forEach(p=>p.resolve(new Response(JSON.stringify([{...episode,name:'STALE FAMILY'}]))));__pending=[]")
            time.sleep(.2);assert not present('STALE FAMILY') and not present('Knee pain')
            account('family_member');nav('ai');wait(lambda:present('Explain locally'));fill('textarea[name=question]','Private synthetic draft')
            js("__delay='/ai/'");click('Explain locally');wait(lambda:js('__pending.length>0'));select('#patient-select','B')
            wait(lambda:js("document.querySelector('#patient-select')?.value==='B'"))
            js("__pending.forEach(p=>p.resolve(new Response(JSON.stringify({answer:{summary:'STALE AI',citations:[]},context:{sources:[]}}),{headers:{'Content-Type':'application/json'}})))")
            time.sleep(.3);assert not present('STALE AI');assert js("document.querySelector('textarea[name=question]')?.value || ''")!='Private synthetic draft'
            passed('patient switching rejects late records and AI and clears protected draft')
            account('family_member');wait(lambda:present('Recorded health readings'));js("__denied='symptom-episodes'");nav('symptoms')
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
            account('family_member');nav('security');wait(lambda:present('Personal information'))
            js("document.querySelector('.header-logout').click()");wait(lambda:js("!!document.querySelector('.pr06-auth')"))
            assert not js("localStorage.getItem('lifora_token')")
            passed('profile navigation and logout')
            print(f'{count}/{count} PR10 mocked browser groups passed; real backend acceptance pending PR20.',flush=True)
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
