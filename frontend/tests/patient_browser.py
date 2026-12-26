"""PR08 checkpoint rendered clinical checks. Mocked API only; no backend/database acceptance.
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

from navigation_browser import FIXTURE as NAV_FIXTURE
ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / 'docs/pr08-screenshots'
CHROME = os.getenv('LIFORA_TEST_CHROME', r'C:/Program Files/Google/Chrome/Application/chrome.exe')
URL = os.getenv('LIFORA_TEST_FRONTEND_URL', 'http://127.0.0.1:5180/')
FIXTURE = NAV_FIXTURE + r"""
window.__scenario = sessionStorage.getItem('clinical_scenario') || 'A';
const navFetch = window.fetch;
const configId='a'.repeat(64), episodeId='b'.repeat(32);
const stamp='2026-12-23T09:00:00Z';
const episode={episode_id:episodeId,patient_id:'A',name:'Knee pain',category:'pain',body_location:'knee',side:'left',onset_at:'2026-10-01T09:00:00Z',onset_precision:'datetime',severity:'moderate',pain_score:null,description:'Synthetic prolonged pain observation',notes:'Synthetic fixture only',occurrence_pattern:'prolonged',status:'active',reported_by:'synthetic@example.invalid',reporter_role:'caregiver',created_at:stamp,updated_at:stamp,resolved_at:null,verification_status:'unverified',previous_episode_id:null,version:2,pain_characteristics:'aching',pain_triggers:null,relieving_factors:null,mobility_impact:'moderate',sleep_impact:'mild',daily_activity_impact:'moderate',pain_pattern:'intermittent'};
function configuration(version=2){const thyroid=__scenario==='C';return {configuration_id:configId,patient_id:'A',parameter_id:thyroid?'custom_thyroid':'blood_pressure',context:thyroid?'routine':'resting',status:'active',version,configuration:{parameter_name:thyroid?'Custom thyroid':'Blood pressure',monitoring_reason:'Synthetic monitoring plan',category:'periodic_measurement',source:'manual',measurement_type:'numeric',structure:thyroid?'single':'multi',components:thyroid?[{identifier:'tsh',name:'TSH',unit:version===1?'µIU/mL':'mIU/L',reference_range:null}]:[{identifier:'systolic',name:'Systolic',unit:'mmHg',reference_range:{lower:90,upper:120}},{identifier:'diastolic',name:'Diastolic',unit:'mmHg',reference_range:{lower:60,upper:80}}],frequency:{kind:'weekly',interval:null,interval_unit:null},clinical_instructions:'Follow your care team instructions.',effective_date:'2026-12-01'}};}
window.fetch=async(url,options={})=>{
 if(!String(url).startsWith('http://127.0.0.1:8000/api/v1'))return navFetch(url,options);
 const path=String(url).split('/api/v1')[1];
 if(!path.startsWith('/patients/A/'))return navFetch(url,options);
 const reply=(body,status=200)=>new Response(JSON.stringify(body),{status,headers:{'Content-Type':'application/json'}});
 if(path.includes('symptom-episodes')||path.includes('pain-summaries')||path.includes('monitoring-')||path.includes('periodic-measurements')||path.includes('/vitals?')){
  __requests.push({path,method:options.method||'GET',cache:options.cache,bearer:!!options.headers?.Authorization});
  if(__delay && path.includes(__delay))return new Promise(resolve=>__pending.push({path,resolve}));
  if(__unavailable && path.includes(__unavailable))return reply({detail:'Synthetic unavailable'},503);
  if(__denied && path.includes(__denied))return reply({detail:'Not permitted'},403);
  if(__scenario==='expired')return reply({detail:'Expired synthetic session'},401);
 }
 if(path.endsWith('/dashboard'))return reply({latest_vitals:__scenario==='empty'?null:{heart_rate_bpm:71,spo2_percent:null,temperature_c:36.8,fall_detected:null,recorded_at:stamp,source:'simulator',signal_quality:'unknown'},unacknowledged_alert_count:0});
 if(path.includes('/vitals?'))return reply(__scenario==='empty'?[]:[{heart_rate_bpm:71,spo2_percent:null,temperature_c:36.8,recorded_at:stamp,source:'simulator',signal_quality:'unknown'}]);
 if(path.includes('/observations?'))return reply([{observation_id:'c'.repeat(64),kind:'created',version:1,recorded_at:stamp,reported_fields:['pain_score'],pain_score:null,status:'active',severity:'moderate',reporter_role:'caregiver'}]);
 if(path.includes('/symptom-episodes?'))return reply(__scenario==='empty'?[]:__scenario==='B'?[{...episode,episode_id:'c'.repeat(32),name:'Seasonal cold',body_location:'upper respiratory tract',side:'not_applicable',pain_characteristics:null,category:'respiratory',occurrence_pattern:'temporary'}]:[episode,{...episode,episode_id:'c'.repeat(32),name:'Recent cough',body_location:'chest',side:'not_applicable',pain_characteristics:null,category:'respiratory',occurrence_pattern:'temporary'}]);
 if(path.includes('/pain-summaries/'))return reply({episode,summary_kind:'calculated_from_reported_observations',window:{start_inclusive:'2026-11-23T09:00:00Z',end_exclusive:stamp},observation_count:1,total_observation_count:1,score_count:0,latest_score:null,latest_score_at:null,score_history:[]});
 if(path.includes('/monitoring-configurations?'))return reply(__scenario==='empty'?[]:__scenario==='A'?[configuration(),{...configuration(),configuration_id:'2'.repeat(64),parameter_id:'glucose',context:'fasting',configuration:{...configuration().configuration,parameter_name:'Glucose',structure:'single',components:[{identifier:'glucose',name:'Glucose',unit:'mg/dL',reference_range:null}]}}]:[configuration()]);
 if(path.includes('/monitoring-schedules/'))return reply({configuration_id:configId,timezone:'UTC',as_of:stamp,status:'due',current_period:{start:'2026-12-21T00:00:00Z',end:'2026-12-28T00:00:00Z',configuration_version:2,status:'due'},next_scheduled_at:'2026-12-28T00:00:00Z',upcoming_period:null,periods:[],has_older_periods:false});
 if(path.includes('/periodic-measurements/trends'))return reply({summary_kind:'calculated_from_recorded_measurements',groups:[1,2].map(version=>({configuration_version:version,configuration_snapshot:configuration(version),components:Object.fromEntries(configuration(version).configuration.components.map(component=>[component.identifier,{unit:component.unit,points:[{measurement_id:String(version).repeat(64),measured_at:stamp,value:__scenario==='C'?2.5:component.identifier==='systolic'?118:76}],count:1,minimum:__scenario==='C'?2.5:component.identifier==='systolic'?118:76,maximum:__scenario==='C'?2.5:component.identifier==='systolic'?118:76}]))}))});
 if(path.includes('/periodic-measurements?'))return reply([{measurement_id:'d'.repeat(64),configuration_id:configId,configuration_version:2,configuration_snapshot:configuration(),context:configuration().context,measured_at:stamp,source:'manual',values:Object.fromEntries(configuration().configuration.components.map(component=>[component.identifier,{value:__scenario==='C'?2.5:component.identifier==='systolic'?118:76,unit:component.unit}]))}]);
 return navFetch(url,options);
};
"""
FIXTURE += r"""
const clinicalFetch=window.fetch;
window.__clinicalCalls=[];window.__commandFailure='';window.__aiState='local_summary';window.__receiptVersion=0;
let condition={condition_id:'e'.repeat(64),name:'Reported hypertension',description:'Synthetic patient report',reported_onset_date:'2026-01-01',medical_history:'Synthetic only',source:'patient_self_report',verification_status:'needs_clarification',clinical_status:'unknown',version:1,created_at:stamp,updated_at:stamp,last_review:{action:'request_clarification',reason:'Please clarify your history.',recorded_at:stamp}};
let medication={medication_id:'f'.repeat(64),schema_version:2,name:'Synthetic personal tablet',generic_name:null,form:'tablet',strength:null,strength_unit:null,dose:1,dose_unit:'tablet',route:'oral',schedule:{kind:'daily',timezone:'UTC',times:['08:00'],weekdays:[],interval_days:null},start_date:'2026-12-01',end_date:null,purpose:'Synthetic test only',instructions:'Synthetic instructions',condition_id:null,category:'self_reported',verification_status:'non_doctor_verified',status:'active',applicability:'active',version:1};
let personalRecords=[];
const alert={alert_id:'synthetic-alert',category:'health_follow_up',severity:'informational',status:'open',evaluation_state:'evaluated',title:'Synthetic follow-up',message:'Synthetic fixture only',source_module:'symptoms',created_at:stamp};
window.fetch=async(url,options={})=>{
 if(!String(url).startsWith('http://127.0.0.1:8000/api/v1'))return clinicalFetch(url,options);
 const path=String(url).split('/api/v1')[1], method=options.method||'GET';
 const reply=(body,status=200)=>new Response(JSON.stringify(body),{status,headers:{'Content-Type':'application/json'}});
 const body=typeof options.body==='string'?JSON.parse(options.body):null;
 if(path.includes('medical-conditions')||path.includes('medication-records')||path.includes('/receipt')||path==='/notification-preferences'||path.includes('/ai/'))__clinicalCalls.push({path,method,body,key:options.headers?.['Idempotency-Key']});
 if(method==='POST' && !path.includes('/ai/') && __commandFailure){if(__commandFailure==='network'){__commandFailure='';throw new TypeError('Synthetic response lost');}if(__commandFailure==='conflict'){__commandFailure='';condition.version++;return reply({detail:'Record changed; refresh'},409);}}
 if(path.includes('/medical-conditions')){
  if(method==='POST'){condition={...condition,verification_status:'pending_review',version:condition.version+1};return reply(condition);}
  if(path.includes('/history'))return reply([{version:condition.version,action:'request_clarification',reason:'Synthetic review',recorded_at:stamp,actor_role:'doctor',actor:'Synthetic Doctor',snapshot:condition}]);
  return reply(__scenario==='empty'?[]:[condition]);
 }
 if(path.includes('/clinical-notes'))return reply(__scenario==='empty'?[]:[{note_id:'synthetic-note',category:'follow_up',visibility:'patient',text:'Synthetic shared note; not real clinical information.',reported_by:'Synthetic Doctor',created_at:stamp,updated_at:stamp,version:1}]);
 if(path.includes('/medication-eligibility'))return reply({total:1,offset:0,items:[],errors:[],complete:true});
 if(path.includes('/medication-records')){
  if(method==='POST'){if(path.endsWith('/personal')){const created={...medication,...body,medication_id:'3'.repeat(64)};personalRecords.push(created);return reply(created);}medication={...medication,...(body.medication||{}),...(path.endsWith('/lifecycle')?{status:body.status}:{}),version:medication.version+1};return reply(medication);}
  if(path.includes('/summary'))return reply({as_of:stamp,applicability:'active',history_complete:true,notification_eligible:false,counts_due_scheduled:{taken:1,missed:0,skipped:0,refused:0,not_recorded:2},last_recorded_administration:stamp});
  if(path.includes('/occurrences')||path.includes('/adherence'))return reply({total:1,offset:0,items:[{occurrence_id:'0'.repeat(64),scheduled_at:stamp,actual_at:null,medication_version:1,status:'not_recorded'}]});
  if(path.includes('/history'))return reply([{version:1,action:'self_reported',recorded_at:stamp,reason:'Initial record',snapshot:medication}]);
  return reply(__scenario==='empty'?[]:[medication,{...medication,medication_id:'1'.repeat(64),name:'Synthetic prescription',category:'doctor_prescribed',verification_status:'doctor_prescribed'},...personalRecords]);
 }
 if(path.includes('/health-alert-evaluations'))return reply({total:1,offset:0,items:[{source_module:'symptoms',state:'failed',reason:'Synthetic unavailable source',updated_at:stamp}]});
 if(path.includes('/health-alerts')){
  if(path.endsWith('/receipt')){__receiptVersion++;return reply({state:'acknowledged',version:__receiptVersion,alert_id:alert.alert_id});}
  if(path.includes('/history'))return reply({total:1,offset:0,items:[{at:stamp,action:'created'}]});
  if(path.includes('/health-alerts/'))return reply({alert,own_notification:{state:__receiptVersion?'acknowledged':'unread',version:__receiptVersion,delivery:[]}});
  return reply({total:__scenario==='empty'?0:1,offset:0,items:__scenario==='empty'?[]:[alert]});
 }
 if(path.startsWith('/notifications/unread-count'))return reply({count:__receiptVersion?0:1});
 if(path.startsWith('/notifications?'))return reply({total:1,offset:0,items:[{alert,notification:{state:__receiptVersion?'acknowledged':'unread',version:__receiptVersion,delivery:[]}}]});
 if(path==='/notification-preferences')return reply({in_app:true,email:false,version:0});
 if(path.endsWith('/report-index')||path.endsWith('/report-retrieval'))return reply({state:'success',recovered:true,membership_complete:false,items:[],report_states:{indexed:1,failed:1},missing_indexed_report_ids:['synthetic-report']});
 if(path.includes('/ai/')){
  if(__delay==='/ai/')return new Promise(resolve=>__pending.push({path,resolve}));
  if(__aiState==='conflict')return reply({detail:'Evidence changed'},409);
  const context={patient_id:'A',as_of:stamp,window:{start:'2026-12-16T09:00:00Z',end_exclusive:stamp},sources:[{source_id:'C1',module:'conditions',record_id:condition.condition_id,record_version:condition.version,data:{name:condition.name,verification_status:condition.verification_status,updated_at:stamp}}],availability:{conditions:{state:'available',coverage:'complete_selected_scope'},reports:{state:'index_unavailable',recovered:true,membership_complete:false}},limitations:['Synthetic partial evidence fixture']};
  if(path.endsWith('/context'))return reply(context);
  return reply({state:__aiState,provider_state:__aiState==='provider_unavailable'?'cloud_transmission_disabled':'not_requested',context,answer:__aiState==='provider_unavailable'?null:{summary:'Synthetic local summary of recorded evidence.',citations:['C1']},evidence_state:'partial_evidence',interpretation_status:'non_authoritative',limitations:['Not a diagnosis']});
 }
 return clinicalFetch(url,options);
};
"""

def run():
    with socket.socket() as check:
        check.bind(('127.0.0.1', 9238))
    SHOTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='lifora_pr08_browser_') as temp:
        proc = subprocess.Popen([CHROME, '--headless=new', '--no-first-run', '--no-default-browser-check',
            '--disable-background-networking','--disable-sync','--disable-extensions',
            '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1',
            '--remote-debugging-port=9238', '--user-data-dir=' + temp, 'about:blank'],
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
                    with urlopen('http://127.0.0.1:9238/json',timeout=1) as response:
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
            viewport(1440,900)
            navigate()
            account('patient')
            wait(lambda:present('Recorded minimum 71'))
            assert present('Unavailable') and not js("!!document.querySelector('#patient-select')")
            assert not present('Add a reading') and not present('Medicine box opened')
            assert js("document.querySelectorAll('.clinical-trend svg circle').length") == 2
            shot('01-patient-desktop-mocked')
            passed('patient identity, missing values and accessible single-point charts')
            for width in [360,390,768,1440]:
                viewport(width,900 if width>=768 else 844)
                shot('layout-'+str(width)+'-mocked')
            viewport(390,844)
            shot('02-patient-mobile-mocked')
            js("document.querySelector('.mobile-menu').click()")
            wait(lambda:js("document.querySelector('.pr07-sidebar').getAttribute('aria-modal')==='true'"))
            shot('mobile-drawer-390-mocked')
            assert js("document.querySelector('.pr07-main').inert")
            press('Escape','Escape',27)
            assert js("document.activeElement.className")=='mobile-menu'
            js("document.querySelector('.clinical-trend').scrollIntoView()")
            shot('mobile-trends-390-mocked')
            js('window.scrollTo(0,0)')
            passed('mobile readings without horizontal overflow')
            viewport(1440,900)
            click('Symptoms and pain');wait(lambda:present('View Knee pain history'))
            assert not present('Record a symptom')
            click('View Knee pain history');wait(lambda:present('Reported scores: 0'))
            assert present('Newly reported pain score: Not recorded')
            js("document.querySelector('.clinical-detail').scrollIntoView()")
            shot('03-symptoms-pain-mocked')
            js('window.scrollTo(0,0)')
            passed('read-only episodes, observations and missing pain scores')
            click('Personalized monitoring');wait(lambda:present('View Blood pressure measurements'))
            assert present('Glucose') and not present('HbA1c')
            click('View Blood pressure measurements');wait(lambda:present('Configuration version 1'))
            assert present('Backend schedule: due') and present('Systolic (mmHg)') and present('Diastolic (mmHg)')
            shot('04-monitoring-mocked')
            passed('configured parameters only, backend schedule and separate versions')
            js("sessionStorage.setItem('clinical_scenario','C')")
            account('patient');click('Personalized monitoring');wait(lambda:present('View Custom thyroid measurements'))
            click('View Custom thyroid measurements');wait(lambda:present('Configuration version 1'))
            assert present('µIU/mL') and present('mIU/L')
            js("[...document.querySelectorAll('.clinical-detail h4')].find(e=>e.textContent==='Configuration version 1').scrollIntoView()")
            shot('05-thyroid-versions-mocked')
            js('window.scrollTo(0,0)')
            passed('custom thyroid components and historical units')
            js("sessionStorage.setItem('clinical_scenario','B')")
            account('patient');click('Personalized monitoring');wait(lambda:present('View Blood pressure measurements'))
            assert not present('Glucose')
            click('Symptoms and pain');wait(lambda:present('Seasonal cold'))
            passed('hypertension-only scenario does not invent diabetes monitoring')
            js("sessionStorage.setItem('clinical_scenario','empty')")
            account('patient');wait(lambda:present('No recorded values in this view.'))
            assert not present('Recorded minimum')
            click('Symptoms and pain');wait(lambda:present('No symptom episodes recorded'))
            click('Personalized monitoring');wait(lambda:present('No active monitoring configurations recorded'))
            shot('06-empty-monitoring-mocked')
            passed('honest empty readings, symptoms and monitoring')
            js("sessionStorage.setItem('clinical_scenario','A')")
            account('patient');js("window.__unavailable='symptom-episodes'")
            click('Symptoms and pain');wait(lambda:present('Symptom episodes is unavailable'))
            assert not present('No symptom episodes recorded')
            js("window.__unavailable=''");click('Retry symptom episodes');wait(lambda:present('View Knee pain history'))
            passed('service failure remains distinct from empty, retry succeeds')
            click('Readings and trends');js("window.__delay='symptom-episodes'")
            click('Symptoms and pain');wait(lambda:present('Loading symptom episodes'))
            click('Personalized monitoring');wait(lambda:present('View Blood pressure measurements'))
            js("__pending.forEach(p=>p.resolve(new Response(JSON.stringify([episode]))));__pending=[];window.__delay=''")
            assert not present('Knee pain')
            passed('route change rejects late symptom response')
            click('Readings and trends');js("window.__delay='symptom-episodes'")
            click('Symptoms and pain');wait(lambda:present('Loading symptom episodes'))
            js("document.querySelector('.header-logout').click()");wait(lambda:js("!!document.querySelector('.pr06-auth')"))
            js("__pending.forEach(p=>p.resolve(new Response(JSON.stringify([episode]))));__pending=[]")
            time.sleep(.15)
            assert not present('Knee pain') and not js("localStorage.getItem('lifora_token')")
            passed('logout rejects late protected response')
            account('patient');js("window.__denied='symptom-episodes'")
            click('Symptoms and pain');wait(lambda:not js("!!document.querySelector('.clinical-portal')"))
            assert not present('Knee pain') and not present('Recorded minimum 71')
            assert js("!!localStorage.getItem('lifora_token')")
            passed('403 clears affected patient scope without logging out')
            js("sessionStorage.setItem('clinical_scenario','expired')")
            cdp('Page.navigate',{'url':URL+'?expired=1'})
            wait(lambda:js("!!document.querySelector('.pr06-auth')"))
            assert not present('Recorded health readings') and not js("localStorage.getItem('lifora_token')")
            passed('401 clears session and protected content')
            js("sessionStorage.setItem('clinical_scenario','A')")
            account('patient');click('Conditions and notes');wait(lambda:present('Needs clarification'))
            assert present('Synthetic shared note') and not present('Confirm diagnosis')
            js("document.querySelector('.clinical-stack>section:last-child').scrollIntoView({block:'end'})")
            shot('07-conditions-notes-mocked')
            js('window.scrollTo(0,0)')
            fill('textarea[name=response]','Synthetic clarification')
            js("window.__commandFailure='network'")
            js("document.querySelector('textarea[name=response]').closest('form').requestSubmit()")
            wait(lambda:present('Retry identical request'))
            click('Retry identical request');wait(lambda:present('pending review'))
            calls=js("__clinicalCalls.filter(c=>c.path.endsWith('/clarifications')&&c.method==='POST')")
            assert len(calls)==2 and calls[0]['key']==calls[1]['key'] and calls[0]['body']==calls[1]['body']
            assert calls[0]['body']=={'expected_version':1,'response':'Synthetic clarification'}
            passed('condition clarification, shared notes and exact idempotent retry')
            js("[...document.querySelectorAll('summary')].find(e=>e.textContent==='Report a condition').click()")
            fill('input[name=name]','Synthetic self-report')
            js("window.__commandFailure='conflict';document.querySelector('input[name=name]').closest('form').requestSubmit()")
            wait(lambda:present('Record conflict'))
            assert js("__clinicalCalls.some(c=>c.path.endsWith('/medical-conditions')&&c.body?.reported_onset_date===null&&!('verification_status' in c.body))")
            passed('condition payload compatibility and visible 409 refresh')
            click('Medications');wait(lambda:present('Synthetic prescription'))
            assert js("[...document.querySelectorAll('.clinical-medications>.clinical-card')].filter(e=>e.innerText.includes('Synthetic prescription')).every(e=>!e.innerText.includes('Update personal record'))")
            click('Schedule and history for Synthetic personal tablet');wait(lambda:present('Not recorded: 2'))
            js("document.querySelector('.clinical-medications .clinical-detail').scrollIntoView()")
            shot('08-medications-mocked')
            js('window.scrollTo(0,0)')
            assert present('Missed: 0')
            js("[...document.querySelectorAll('summary')].find(e=>e.textContent==='Update personal record').click()")
            fill('input[name=reason]','Synthetic correction')
            js("document.querySelector('input[name=reason]').closest('form').requestSubmit()")
            wait(lambda:js("__clinicalCalls.some(c=>c.path.endsWith('/updates'))"))
            update=js("__clinicalCalls.find(c=>c.path.endsWith('/updates')).body")
            assert update['expected_version']==1 and update['medication']['dose']==1 and 'category' not in update['medication']
            wait(lambda:present('Synthetic personal tablet'))
            js("[...document.querySelectorAll('summary')].find(e=>e.textContent==='Add personal medication').click()")
            for name,value in [('name','Synthetic new medication'),('form','tablet'),('dose','1'),('dose_unit','tablet'),('route','oral'),('start_date','2026-12-01')]:
                fill('details input[name='+name+']',value)
            viewport(360,844)
            js("document.querySelector('input[name=name]').scrollIntoView({block:'start'})")
            shot('mobile-medication-form-360-mocked')
            assert js("[...document.querySelectorAll('.clinical-medications input:not([type=hidden])')].filter(e=>e.getBoundingClientRect().width).every(e=>e.getBoundingClientRect().width>=230)")
            viewport(1440,900);js('window.scrollTo(0,0)')
            js("document.querySelector('input[name=name]').closest('form').requestSubmit()")
            wait(lambda:js("__clinicalCalls.some(c=>c.path.endsWith('/personal')&&c.method==='POST')"))
            wait(lambda:present('Synthetic personal tablet'))
            js("[...document.querySelectorAll('summary')].find(e=>e.textContent==='Close personal record').click()")
            select('select[name=status]','discontinued')
            fill('form:has(select[name=status]) input[name=reason]','Synthetic course closed')
            js("document.querySelector('select[name=status]').closest('form').requestSubmit()")
            wait(lambda:js("__clinicalCalls.some(c=>c.path.endsWith('/lifecycle'))"))
            wait(lambda:present('discontinued'))
            passed('personal medication update contract, prescriptions read-only and unknown adherence')
            click('Alerts and notifications');wait(lambda:present('Your unread notifications: 1'))
            click('Details and notification actions');wait(lambda:present('Save notification state'))
            select('select[name=action]','acknowledge')
            js("document.querySelector('select[name=action]').closest('form').requestSubmit()")
            wait(lambda:present('Your unread notifications: 0'))
            assert present('Clinical lifecycle: open')
            click('Notification inbox');wait(lambda:present('Your notification: acknowledged'))
            js("document.querySelector('.clinical-portal .panel>.clinical-card').scrollIntoView({block:'center'})")
            shot('09-alerts-notifications-mocked')
            js('window.scrollTo(0,0)')
            js("[...document.querySelectorAll('summary')].find(e=>e.textContent==='Your notification preferences').click()")
            js("document.querySelector('input[name=in_app]').click();document.querySelector('input[name=in_app]').closest('form').requestSubmit()")
            wait(lambda:js("__clinicalCalls.some(c=>c.path==='/notification-preferences'&&c.method==='POST')"))
            assert js("__clinicalCalls.find(c=>c.path==='/notification-preferences'&&c.method==='POST').body.email") is False
            passed('recipient acknowledgement stays separate from resolution and unread count')
            click('AI assistance');fill('textarea[name=question]','Explain recorded evidence')
            click('Explain locally');wait(lambda:present('Synthetic local summary'))
            assert present('C1') and present('partial evidence') and present('Recovered generation')
            js("document.querySelector('.clinical-ai details').open=true")
            js("document.querySelector('.clinical-ai details').scrollIntoView({block:'end'})")
            shot('10-ai-citations-mocked')
            js('window.scrollTo(0,0)')
            assert js("__clinicalCalls.filter(c=>c.path.endsWith('/explanations')).every(c=>c.body.mode==='local')")
            js("window.__aiState='provider_unavailable'");click('Explain locally');wait(lambda:present('No provider explanation is available'))
            assert not present('Synthetic local summary')
            js("window.__aiState='conflict'");click('Explain locally');wait(lambda:present('Previous context and citations were discarded'))
            assert not present('C1:')
            passed('local AI citations, partial reports, provider failure and stale 409 clearing')
            click('View recorded context');wait(lambda:present('Evidence changed'))
            js("window.__aiState='local_summary'");click('View recorded context');wait(lambda:present('Authorized context'))
            passed('actual authorized context endpoint')
            nav('reports');wait(lambda:present('Report evidence availability'))
            assert present('Incomplete report coverage')
            shot('11-reports-mocked')
            wait(lambda:present('Synthetic-A.pdf'))
            js("(()=>{const file=new File(['%PDF-1.4 Synthetic fixture'],'synthetic-upload.pdf',{type:'application/pdf'});const dt=new DataTransfer();dt.items.add(file);const e=document.querySelector('input[type=file]');e.files=dt.files;e.dispatchEvent(new Event('change',{bubbles:true}));})()")
            click('Upload report');wait(lambda:present('Synthetic upload fixture accepted'))
            click('Retry processing');wait(lambda:present('Processing queued again'))
            click('View');wait(lambda:js("!!document.querySelector('.report-viewer iframe')"))
            assert js('__created')>0
            click('Close viewer');assert js('__revoked')>0
            cdp('Browser.setDownloadBehavior',{'behavior':'deny'})
            click('Download');wait(lambda:js("__requests.some(r=>r.path.endsWith('/download'))"))
            assert js("__requests.filter(r=>r.path.includes('/reports')).every(r=>r.cache==='no-store'&&r.bearer)")
            passed('existing reports preserved alongside recovered incomplete index availability')
            # Validate actual submitted browser bodies without importing routes/database modules.
            import sys
            sys.path.insert(0,str(ROOT/'backend'))
            from app.diagnosis_schemas import SelfReport, Clarification
            from app.medication_schemas import MedicationFields, MedicationUpdate, Lifecycle
            schemas=[('/medical-conditions',SelfReport),('/clarifications',Clarification),('/personal',MedicationFields),('/updates',MedicationUpdate),('/lifecycle',Lifecycle)]
            checked=0
            for call in js('__clinicalCalls'):
                if call['method']!='POST': continue
                for suffix,schema in schemas:
                    if call['path'].endswith(suffix):schema.model_validate(call['body']);checked+=1
            assert checked>=6
            from app.monitoring_schemas import MonitoringCreate, validate_parameter
            from app.symptom_schemas import EpisodeCreate
            config=js('configuration()')
            model=MonitoringCreate.model_validate({key:config[key] for key in ['parameter_id','context','configuration','status']})
            validate_parameter(model.parameter_id,model.context,model.configuration)
            episode_data=js('episode')
            EpisodeCreate.model_validate({key:value for key,value in episode_data.items() if key in EpisodeCreate.model_fields})
            checked+=2
            print(f'{checked} submitted command schema probes passed; no database imports.',flush=True)
            nav('overview');click('AI assistance');fill('textarea[name=question]','Synthetic delayed context')
            js("window.__delay='/ai/'");click('Explain locally');wait(lambda:js('__pending.length>0'))
            js("document.querySelector('.header-logout').click()")
            wait(lambda:js("!!document.querySelector('.pr06-auth')"))
            js("__pending.forEach(p=>p.resolve(new Response(JSON.stringify({answer:{summary:'STALE AI',citations:[]},context:{sources:[]}}),{headers:{'Content-Type':'application/json'}})))")
            time.sleep(.15);assert not present('STALE AI')
            passed('late AI context discarded after logout')

            print(f'{count}/{count} PR08 browser groups passed; mocked API only; real backend acceptance pending PR20.',flush=True)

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
