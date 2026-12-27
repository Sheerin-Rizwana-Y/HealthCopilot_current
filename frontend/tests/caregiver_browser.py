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


from patient_browser import FIXTURE as PATIENT_FIXTURE
ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / 'docs/pr09-screenshots'
CHROME = os.getenv('LIFORA_TEST_CHROME', r'C:/Program Files/Google/Chrome/Application/chrome.exe')
URL = os.getenv('LIFORA_TEST_FRONTEND_URL', 'http://127.0.0.1:5189/')
FIXTURE = PATIENT_FIXTURE + r"""
window.__careEmergency=false;window.__emergencyCalls=[];const emergency={event_id:'synthetic-emergency',event_type:'inactivity_warning',severity:'warning',state:'active',status:'active',local_alarm_state:'silent',reasons:['Synthetic exercise only'],created_at:stamp,acknowledged:false,person_responded:false};
window.__careCalls=[];window.__careFailure='';window.__careDelay='';window.__carePending=[];
window.__confirmLeave=false;window.confirm=()=>__confirmLeave;
const careFetch=window.fetch, replay=new Map();
const episodes={A:[{...episode},{...episode,episode_id:'e'.repeat(32),name:'Resolved knee pain',status:'resolved',resolved_at:'2026-12-20T09:00:00Z'}],B:[{...episode,episode_id:'9'.repeat(32),patient_id:'B',name:'Patient B cold',category:'cold',occurrence_pattern:'temporary'}]};
const observations={};
const measurements={A:[],B:[]};
const meds={A:[{...medication,category:'doctor_prescribed',name:'Synthetic prescription',patient_id:'A'},{...medication,medication_id:'9'.repeat(64),name:'Synthetic PRN',schedule:{kind:'as_needed',timezone:'UTC',times:[],weekdays:[],interval_days:null},patient_id:'A'}],B:[]};
const adherence={};
const configs=id=> id==='B'?[{...configuration(),patient_id:'B'}]:[configuration(),{...configuration(),configuration_id:'3'.repeat(64),parameter_id:'custom_thyroid',configuration:{...configuration().configuration,parameter_name:'Thyroid laboratory',structure:'single',source:'laboratory',components:[{identifier:'tsh',name:'TSH',unit:'mIU/L'}]}},{...configuration(),configuration_id:'4'.repeat(64),parameter_id:'glucose',context:'fasting',configuration:{...configuration().configuration,parameter_name:'Fasting glucose',structure:'single',components:[{identifier:'glucose',name:'Glucose',unit:'mg/dL'}]}}];
window.fetch=async(url,options={})=>{
 const path=String(url).split('/api/v1')[1];if(!path)return careFetch(url,options);
 const match=path.match(/^\/patients\/([AB])\/(.*)$/);if(!match)return careFetch(url,options);
 const id=match[1],tail=match[2],method=options.method||'GET',body=typeof options.body==='string'?JSON.parse(options.body):null;
 const clinical=/^(symptom-episodes|pain-summaries|monitoring-configurations|monitoring-schedules|periodic-measurements|medication-records|medication-eligibility)/.test(tail);
 if(__careEmergency && tail.startsWith('emergency')){
   const reply=data=>new Response(JSON.stringify(data),{headers:{'Content-Type':'application/json'}});
   if(method==='POST'){__emergencyCalls.push({path,body});if(tail.endsWith('/acknowledge'))emergency.acknowledged=true;if(tail.endsWith('/respond'))emergency.person_responded=true;if(tail.endsWith('/resolve'))emergency.status='resolved';return reply(emergency);}
   if(tail==='emergency')return reply({monitoring_status:'warning',active_events:emergency.status==='resolved'?[]:[emergency]});
   if(tail.startsWith('emergency-events'))return reply([emergency]);
   if(tail==='emergency-contacts')return reply([{contact_id:'synthetic-contact',name:'Synthetic emergency contact',relationship:'family',phone:'Synthetic phone withheld'}]);
 }
 if(!clinical && __denied && tail.includes(__denied))return new Response(JSON.stringify({detail:'Not permitted'}),{status:403,headers:{'Content-Type':'application/json'}});
 if(!clinical)return careFetch(url,options);
 const call={path,method,body,key:options.headers?.['Idempotency-Key'],bearer:!!options.headers?.Authorization,cache:options.cache};__careCalls.push(call);
 const reply=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json'}});
 if(__careDelay && tail.includes(__careDelay))return new Promise(resolve=>__carePending.push({path,resolve}));
 if(__denied && tail.includes(__denied))return reply({detail:'Not permitted'},403);
 if(__mode==='expired')return reply({detail:'Expired'},401);
 if(method==='POST'){
  if(__careFailure==='conflict'){__careFailure='';if(tail.startsWith('symptom-episodes/'))episodes[id][0].version++;return reply({detail:'Version conflict'},409);}
  if(__careFailure==='validation'){__careFailure='';return reply({detail:[{loc:['body','measured_at'],msg:'Select the applicable configuration time'}]},422);}
  if(replay.has(call.key))return reply(replay.get(call.key));
  let result={};
  if(tail==='symptom-episodes'){result={...episode,...body,episode_id:'7'.repeat(32),patient_id:id,version:1,status:'active'};episodes[id].push(result);}
  else if(tail.startsWith('symptom-episodes/')){const e=episodes[id].find(e=>e.episode_id===tail.split('/')[1]);Object.assign(e,body,{version:e.version+1});if(tail.endsWith('/resolve'))Object.assign(e,{status:'resolved',resolved_at:'2026-12-26T09:00:00Z'});(observations[e.episode_id]||=[]).push({observation_id:String(e.version),version:e.version,kind:tail.endsWith('/resolve')?'resolved':'progress',recorded_at:stamp,...body,reported_fields:Object.keys(body)});result=e;}
  else if(tail==='periodic-measurements'){result={...body,measurement_id:'6'.repeat(64)};measurements[id].push(result);}
  else if(tail.includes('/adherence')){const medId=tail.split('/')[1],oid=body.occurrence_id||tail.split('/')[3],old=adherence[oid];result={...old,...body,actual_at:body.actual_at||null,medication_id:medId,adherence_id:oid,occurrence_id:oid,version:(old?.version||0)+1,local_date:'2026-12-26'};result.history=[...(old?.history||[]),{version:result.version,reason:body.reason,recorded_at:stamp,actor_role:'caregiver',snapshot:{...result,history:undefined}}];adherence[oid]=result;}
  replay.set(call.key,JSON.parse(JSON.stringify(result)));
  if(__careFailure==='network'){__careFailure='';throw new TypeError('Synthetic lost response after persistence');}
  return reply(result,201);
 }
 if(tail.startsWith('symptom-episodes?')){const q=new URLSearchParams(tail.split('?')[1]),status=q.get('status');return reply(episodes[id].filter(e=>!status||status==='all'||(status==='ongoing'?e.status!=='resolved':e.status===status)));}
 if(tail.includes('/observations?'))return reply(observations[tail.split('/')[1]]||[{observation_id:'initial',version:1,kind:'created',recorded_at:stamp,status:'active',pain_score:null,reported_fields:[]}]);
 if(tail.startsWith('pain-summaries/'))return reply({score_count:0,latest_score:null,score_history:[]});
 if(tail.startsWith('monitoring-configurations?'))return reply(configs(id));
 if(tail.startsWith('monitoring-configurations/')){const c=configs(id).find(c=>c.configuration_id===tail.split('/')[1]);return reply([{version:1,snapshot:{...c,version:1}},{version:c.version,snapshot:c}]);}
 if(tail.startsWith('monitoring-schedules/'))return reply({status:measurements[id].some(m=>m.configuration_id===tail.split('/')[1].split('?')[0])?'completed':'due',timezone:'UTC',as_of:stamp,periods:[],next_scheduled_at:'2026-12-28T00:00:00Z'});
 if(tail.startsWith('periodic-measurements/trends'))return reply({groups:[]});
 if(tail.startsWith('periodic-measurements?'))return reply(measurements[id].filter(m=>m.configuration_id===new URLSearchParams(tail.split('?')[1]).get('configuration_id')));
 if(tail.startsWith('medication-records?'))return reply(meds[id]);
 if(tail.startsWith('medication-eligibility'))return reply({complete:true,errors:[]});
 if(tail.startsWith('medication-records/')){
  const medId=tail.split('/')[1];
  if(tail.includes('/adherence/')&&tail.includes('/history'))return reply(adherence[tail.split('/')[3]]?.history||[]);
  if(tail.includes('/history'))return reply([{version:1,snapshot:meds[id].find(m=>m.medication_id===medId)}]);
  if(tail.includes('/summary'))return reply({as_of:stamp,history_complete:true,counts_due_scheduled:{not_recorded:1,taken:Object.values(adherence).filter(a=>a.status==='taken').length},notification_eligible:false});
  if(tail.includes('/adherence'))return reply({items:Object.values(adherence).filter(a=>a.medication_id===medId)});
  if(tail.includes('/occurrences')){const a=adherence['8'.repeat(64)];return reply({items:medId==='9'.repeat(64)?[]:[{occurrence_id:'8'.repeat(64),medication_version:1,scheduled_at:'2026-12-26T08:00:00Z',due:true,status:a?.status||'not_recorded',adherence_id:a?.adherence_id||null,adherence_version:a?.version||0}]});}
 }
 return careFetch(url,options);
};
"""

def run():
    with socket.socket() as check:
        check.bind(('127.0.0.1', 9239))
    SHOTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='lifora_pr09_browser_') as temp:
        proc = subprocess.Popen([CHROME, '--headless=new', '--no-first-run', '--no-default-browser-check',
            '--disable-background-networking','--disable-sync','--disable-extensions',
            '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1',
            '--remote-debugging-port=9239', '--user-data-dir=' + temp, 'about:blank'],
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
                    with urlopen('http://127.0.0.1:9239/json',timeout=1) as response:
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
            submitted=[]
            def passed(label):
                nonlocal count
                count+=1
                submitted.extend(js("__careCalls.filter(c=>c.method==='POST')"))
                assert js("__careCalls.every(c=>c.bearer&&c.cache==='no-store')"), 'Missing protected request headers'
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
                js("(()=>{const e=[...document.querySelectorAll('summary')].find(e=>e.textContent==="+json.dumps(text)+");if(!e)throw Error('Missing details');e.parentElement.open=true;})()")
            def form(label):
                return "[...document.querySelectorAll('form')].find(f=>[...f.querySelectorAll('button')].some(b=>b.textContent==="+json.dumps(label)+"))"
            def enter(label,values):
                for name,value in values.items():
                    js("(()=>{const f="+form(label)+",e=f.elements.namedItem("+json.dumps(name)+");if(!e)throw Error('Field missing');const proto=e.tagName==='SELECT'?HTMLSelectElement.prototype:e.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;Object.getOwnPropertyDescriptor(proto,'value').set.call(e,"+json.dumps(value)+");e.dispatchEvent(new Event(e.tagName==='SELECT'?'change':'input',{bubbles:true}));})()")
            def save(label):
                js(form(label)+".requestSubmit()")
            def calls(suffix):
                return js("__careCalls.filter(c=>c.method==='POST'&&c.path.endsWith("+json.dumps(suffix)+"))")
            def reset():
                account('caregiver');wait(lambda:present('Recorded health readings'))
            if os.getenv('LIFORA_CARE_EMERGENCY_ONLY'):
                viewport(1440,900);navigate();reset();js("window.__careEmergency=true");nav('emergency');wait(lambda:present('Emergency contacts'));click('Refresh status');wait(lambda:present('Caregiver acknowledge'))
                assert js("[...document.querySelectorAll('button')].find(b=>b.textContent==='Resolve after verification').disabled")
                assert present('Record person check-in') and not js("!!document.querySelector('.contact-editor input')")
                click('Caregiver acknowledge');wait(lambda:not present('Caregiver acknowledge'))
                assert js("__emergencyCalls[0].path.endsWith('/acknowledge')") and present('Resolve after verification')
                click('Record person check-in');wait(lambda:not present('Record person check-in'))
                js("document.querySelector('.resolve-controls input[type=checkbox]').click()")
                fill('.resolve-controls textarea','Synthetic physical safety check performed')
                wait(lambda:js("![...document.querySelectorAll('button')].find(b=>b.textContent==='Resolve after verification').disabled"));click('Resolve after verification')
                wait(lambda:present('No unresolved emergency events'))
                assert js("__emergencyCalls.at(-1).body.safety_confirmed===true")
                passed('active emergency acknowledge/check-in and explicit safety-confirmed resolution; mocked only')
                print('1/1 focused active-emergency browser group passed.',flush=True)
                return
            if os.getenv('LIFORA_CARE_START') != 'monitoring':
                viewport(1440,900);navigate();reset()
                assert js("document.querySelectorAll('.clinical-readings').length")==1
                assert present('Add a reading') and js("document.querySelectorAll('#patient-select option').length")>=2
                assert not present('Report a symptom or pain')
                for width in [360,390,768,1440]:
                    viewport(width,844 if width<768 else 900);shot('overview-'+str(width)+'-mocked')
                viewport(390,844);js("document.querySelector('.mobile-menu').click()")
                wait(lambda:js("document.querySelector('.pr07-main').inert"));shot('drawer-390-mocked');press('Escape','Escape',27)
                viewport(1440,900);passed('assigned patient selection, single overview, manual entry and four responsive widths')

                nav('symptoms');wait(lambda:present('Report a symptom or pain'));details('Report a symptom or pain')
                enter('Save report',{'name':'Synthetic recurrence','onset_at':'2026-12-25T10:00','previous_episode_id':'e'*32,'pain_score':'0','pain_triggers':'Walking','relieving_factors':'Rest','pain_pattern':'intermittent'})
                viewport(360,844);js("document.querySelector('input[name=name]').scrollIntoView({behavior:'instant',block:'start'})");shot('symptom-form-360-mocked');viewport(1440,900);js('window.scrollTo(0,0)')
                js("window.__careFailure='network'");save('Save report');wait(lambda:present('Retry identical request'))
                click('AI assistance');assert present('Retry identical request') and not present('AI assistance and recorded evidence')
                click('Retry identical request');wait(lambda:len(calls('/symptom-episodes'))==2)
                wait(lambda:present('View Synthetic recurrence history'))
                sent=calls('/symptom-episodes');assert sent[0]['key']==sent[1]['key'] and sent[0]['body']==sent[1]['body']
                assert sent[0]['body']['pain_score']==0 and sent[0]['body']['previous_episode_id']=='e'*32 and 'expected_version' not in sent[0]['body']
                passed('linked recurrence, triggers/relief, zero score and identical retry after lost response')

                click('View Knee pain history');wait(lambda:present('Observation history'));details('Record an observation')
                enter('Save observation',{'status':'improving','severity':'mild','pain_triggers':'Walking','relieving_factors':'Rest','mobility_impact':'Less difficult','sleep_impact':'Unchanged','daily_activity_impact':'Walking easier'})
                save('Save observation');wait(lambda:len(calls('/observations'))==1)
                wait(lambda:not present('Observation history'));click('View Knee pain history');wait(lambda:present('Record an observation'))
                assert 'pain_score' not in calls('/observations')[0]['body'];assert calls('/observations')[0]['body']['expected_version']==2
                details('Record an observation');enter('Save observation',{'status':'worsening','notes':'New observation'})
                js("window.__careFailure='conflict'");save('Save observation');wait(lambda:present('Record conflict:'))
                click('View Knee pain history');wait(lambda:present('Record an observation'));details('Record an observation');enter('Save observation',{'status':'worsening','notes':'Reviewed current version'})
                save('Save observation');wait(lambda:len(calls('/observations'))==3);wait(lambda:not present('Observation history'))
                assert calls('/observations')[-1]['body']['expected_version']==4
                click('View Knee pain history');wait(lambda:present('Record an observation'));details('Resolve episode');enter('Confirm resolution',{'notes':'Explicit resolution observed'})
                save('Confirm resolution');wait(lambda:len(calls('/resolve'))==1);wait(lambda:not present('Observation history'))
                click('View Knee pain history');wait(lambda:present('This episode is resolved.'))
                js("document.querySelector('.clinical-detail').scrollIntoView({behavior:'instant',block:'start'})");shot('symptoms-history-mocked');js('window.scrollTo(0,0)')
                assert not present('Save observation')
                passed('observation history, improving/worsening, conflict review, explicit resolution and terminal episode')

            else:
                viewport(1440,900);navigate();reset()
            nav('overview');click('Personalized monitoring');wait(lambda:present('View Blood pressure measurements'));click('View Blood pressure measurements');wait(lambda:present('Record a measurement'));details('Record a measurement')
            wait(lambda:present('Configured source: manual'));enter('Record measurement',{'value_systolic':'118','value_diastolic':'76','measured_at':'2026-12-25T10:00'})
            js("window.__careFailure='validation'");save('Record measurement');wait(lambda:present('Select the applicable configuration time'))
            save('Record measurement');wait(lambda:len(calls('/periodic-measurements'))==2);wait(lambda:not present('Measurement history'))
            click('View Blood pressure measurements');wait(lambda:present('Backend schedule: completed'))
            assert calls('/periodic-measurements')[-1]['body']['configuration_version']==2
            assert set(calls('/periodic-measurements')[-1]['body']['values'])=={'systolic','diastolic'}
            passed('dynamic BP, configuration versions, backend validation errors and schedule/history refresh')

            click('View Thyroid laboratory measurements');wait(lambda:present('Thyroid laboratory: recorded monitoring'));details('Record a measurement');wait(lambda:present('Configured source: laboratory'))
            enter('Record measurement',{'value_tsh':'2.5','measured_at':'2026-12-25T10:00'});viewport(390,844);js("document.querySelector('input[name=value_tsh]').closest('form').scrollIntoView({behavior:'instant',block:'start'})");shot('thyroid-form-mocked');viewport(1440,900);save('Record measurement');wait(lambda:len(calls('/periodic-measurements'))==3)
            assert calls('/periodic-measurements')[-1]['body']['source']=='laboratory';assert calls('/periodic-measurements')[-1]['body']['values']['tsh']['unit']=='mIU/L'
            select('#patient-select','B');wait(lambda:js("document.querySelector('.welcome-row h2')?.textContent==='Synthetic patient B'"));click('Personalized monitoring');wait(lambda:present('View Blood pressure measurements'));assert not present('Fasting glucose') and not present('Thyroid laboratory')
            passed('single laboratory parameter and hypertension-only assigned patient without glucose requirements')

            reset();click('Medications');wait(lambda:present('Synthetic prescription'));assert not present('Add personal medication') and not present('Close personal record')
            click('Schedule and history for Synthetic prescription');wait(lambda:present('Record adherence'));details('Record adherence')
            enter('Save adherence',{'status':'taken'});enter('Save adherence',{'actual_at':'2026-12-26T08:10','notes':'Observed administration'})
            js("(()=>{const f="+form('Save adherence')+";f.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));f.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));})()")
            wait(lambda:len(calls('/adherence'))==1);wait(lambda:present('Open Recorded adherence'))
            select('.clinical-medications .clinical-detail select','adherence');wait(lambda:present('Correct adherence record'));details('Correct adherence record')
            enter('Save adherence correction',{'status':'refused','reason':'Corrected observed outcome'});save('Save adherence correction');wait(lambda:len(calls('/corrections'))==1)
            assert calls('/adherence')[0]['body']['occurrence_id']=='8'*64 and calls('/corrections')[0]['body']['expected_version']==1
            wait(lambda:present('Open Recorded adherence'));select('.clinical-medications .clinical-detail select','adherence');wait(lambda:present('Correct adherence record'));details('Original and corrected adherence history');wait(lambda:present('Version 2'))
            js("document.querySelector('.clinical-detail').scrollIntoView({behavior:'instant',block:'start'})");shot('adherence-history-mocked');js('window.scrollTo(0,0)');passed('prescriptions read-only, actual occurrence, duplicate lock, correction and original history')

            click('Schedule and history for Synthetic PRN');wait(lambda:present('Record PRN administration'));details('Record PRN administration');enter('Record PRN Taken',{'actual_at':'2026-12-26T09:00','notes':'Actual PRN administration'})
            save('Record PRN Taken');wait(lambda:len(calls('/adherence'))==2)
            assert calls('/adherence')[-1]['body']['scheduled_at'] is None
            passed('PRN actual Taken using backend-compatible identity')

            nav('reports');wait(lambda:present('Report evidence availability'));assert present('Recovered generation') and present('Incomplete report coverage')
            click('View');wait(lambda:js('__created>0'));click('Download');wait(lambda:js('__requests.some(r=>r.path.endsWith("/download"))'))
            fill('textarea[name=query]','Synthetic evidence');click('Retrieve report evidence');wait(lambda:present('Candidate report matches'))
            nav('ai');wait(lambda:present('AI assistance and recorded evidence'));assert js("document.querySelectorAll('.clinical-ai').length")==1
            fill('textarea[name=question]','Explain recorded evidence');click('Explain locally');wait(lambda:present('Synthetic local summary'));shot('ai-evidence-mocked')
            assert js('__revoked>0');passed('authorized report viewing/download/blob cleanup, recovered evidence and single dedicated AI panel')

            nav('emergency');wait(lambda:present('Emergency contacts'));assert not js("!!document.querySelector('.contact-editor input')")
            passed('emergency destination and read-only contacts preserved')

            reset();nav('symptoms');wait(lambda:present('Report a symptom or pain'));details('Report a symptom or pain');enter('Save report',{'name':'Unsaved draft'})
            navButton="document.querySelector('[data-destination=ai]').click()";js(navButton);assert present('Report a symptom or pain')
            assert js("document.querySelector('input[name=name]').value")=='Unsaved draft'
            select('#patient-select','B');wait(lambda:js("document.querySelector('.welcome-row h2')?.textContent==='Synthetic patient B'"));nav('symptoms');wait(lambda:present('Patient B cold'))
            assert not present('Knee pain') and js("document.querySelector('input[name=name]')?.value||''")==''
            passed('draft navigation protection and patient switching clears protected forms/records')

            reset();js("window.__careDelay='symptom-episodes'");nav('symptoms');wait(lambda:js('__carePending.length>0'));js("window.__careDelay=''");select('#patient-select','B');wait(lambda:js("document.querySelector('.welcome-row h2')?.textContent==='Synthetic patient B'"))
            js("window.__careDelay='';__carePending.forEach(p=>p.resolve(new Response(JSON.stringify([{...episode,name:'STALE PRIVATE EPISODE'}]),{headers:{'Content-Type':'application/json'}})))")
            time.sleep(.25);assert not present('STALE PRIVATE EPISODE');passed('late patient response rejected after scope disposal')


            reset();nav('symptoms');wait(lambda:present('View Knee pain history'));click('View Knee pain history');wait(lambda:present('Record an observation'));details('Record an observation');enter('Save observation',{'notes':'Delayed submission'})
            js("window.__careDelay='/observations'");save('Save observation');wait(lambda:js('__carePending.length>0'));js("window.__careDelay=''");select('#patient-select','B');wait(lambda:js("document.querySelector('.welcome-row h2')?.textContent==='Synthetic patient B'"))
            js("__carePending.forEach(p=>p.resolve(new Response(JSON.stringify({version:99}),{headers:{'Content-Type':'application/json'}})))")
            time.sleep(.2);assert not present('Saved. Authoritative refresh requested.') and not present('Delayed submission')
            passed('late mutation response cannot refresh or notify the new patient scope')

            reset();js("window.__denied='symptom-episodes'");nav('symptoms');wait(lambda:present('Access to that patient is no longer available'))
            assert not present('Knee pain');assert js("!!document.querySelector('.pr07-shell')")
            reset();js("window.__mode='expired'");nav('symptoms');wait(lambda:js("!!document.querySelector('.pr06-auth')"))
            passed('mocked 403 patient clearing and 401 session clearing')

            reset();js("window.__denied='report-index'");nav('reports');wait(lambda:present('Access to that patient is no longer available'));assert not present('Report evidence availability')
            passed('report evidence authorization denial clears patient evidence')

            account('patient');wait(lambda:present('Recorded health readings'));click('Symptoms and pain');wait(lambda:present('View Knee pain history'));assert not present('Report a symptom or pain')
            click('Personalized monitoring');wait(lambda:present('View Blood pressure measurements'));click('View Blood pressure measurements');wait(lambda:present('Measurement history'));assert not present('Record a measurement')
            assert not js("!!document.querySelector('#patient-select')") and not present('Add a reading')
            passed('PR08 patient read-only regression for modified shared panels')

            import sys
            sys.path.insert(0,str(ROOT/'backend'))
            from app.symptom_schemas import EpisodeCreate, ObservationCreate, EpisodeResolve
            from app.measurement_schemas import PeriodicMeasurementCreate
            from app.medication_schemas import AdherenceReport, AdherenceCorrection
            from app.medication_schedule import identity
            seen=set();checked=0
            for call in submitted:
                signature=json.dumps([call['path'],call['body']],sort_keys=True)
                if signature in seen: continue
                seen.add(signature)
                schema=next((model for suffix,model in [('/symptom-episodes',EpisodeCreate),('/observations',ObservationCreate),('/resolve',EpisodeResolve),('/periodic-measurements',PeriodicMeasurementCreate),('/adherence',AdherenceReport),('/corrections',AdherenceCorrection)] if call['path'].endswith(suffix)),None)
                if schema:
                    payload=schema.model_validate(call['body']);checked+=1
                    if schema is AdherenceReport and payload.scheduled_at is None:
                        assert identity(call['path'].split('/')[-2],payload.medication_version,payload.actual_at,True)==payload.occurrence_id
            print(f'{checked} distinct submitted command schema probes passed, including PRN identity interoperability; no database imports.',flush=True)

            print(f'{count}/{count} PR09 caregiver browser groups passed; mocked APIs only.',flush=True)
        except Exception:
            if ws:
                print('SYNTHETIC FAILURE VIEW:',ascii(js('document.body.innerText')[-9000:]),flush=True)
            raise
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
