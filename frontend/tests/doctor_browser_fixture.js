window.__docCalls=[];window.__docMode='';window.__docPending=[];
const doctorFetch=window.fetch, docReplay=new Map();
let configs=[configuration(),{...configuration(),configuration_id:'2'.repeat(64),parameter_id:'glucose',context:'fasting',configuration:{...configuration().configuration,parameter_name:'Glucose',structure:'single',components:[{identifier:'value',name:'Glucose',unit:'mg/dL'}]}}];
condition.verification_status='pending_review';
let docNotes=[{note_id:'own',reported_by:'synthetic@example.invalid',category:'observation',text:'Synthetic own private note',visibility:'author_only',version:1},{note_id:'team',reported_by:'other@example.invalid',category:'follow_up',text:'Synthetic team note',visibility:'care_team',version:1},{note_id:'hidden',reported_by:'other@example.invalid',text:'OTHER DOCTOR PRIVATE',visibility:'author_only',version:1}];
let prescriptions=[{...medication,medication_id:'1'.repeat(64),name:'Synthetic prescription',category:'doctor_prescribed',verification_status:'doctor_prescribed',prescription_source:'Synthetic clinic'}];
let docHistory=[];
window.fetch=async(url,options={})=>{
 const path=String(url).split('/api/v1')[1]||'',method=options.method||'GET';
 const body=typeof options.body==='string'?JSON.parse(options.body):null;
 const reply=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json'}});
 if(path)__docCalls.push({path,method,body,key:options.headers?.['Idempotency-Key'],bearer:!!options.headers?.Authorization,cache:options.cache});
 if(__role!=='doctor'||!path.startsWith('/patients/A/'))return doctorFetch(url,options);
 const clinical=/monitoring-configurations|medical-conditions|diagnoses|clinical-notes|medication-records/.test(path);
 if(!clinical)return doctorFetch(url,options);
 if(__denied&&path.includes(__denied))return reply({detail:'Not permitted'},403);
 if(__delay&&path.includes(__delay))return new Promise(resolve=>__pending.push({path,resolve}));
 const id=path.split('/')[4];
 let row=path.includes('/monitoring-configurations')?configs.find(r=>r.configuration_id===id):path.includes('/clinical-notes')?docNotes.find(r=>r.note_id===id):path.includes('/medication-records')?prescriptions.find(r=>r.medication_id===id):condition;
 if(method!=='GET'){
  const key=options.headers?.['Idempotency-Key'];
  if(docReplay.has(key))return reply(docReplay.get(key));
  if(__docMode==='conflict'){__docMode='';if(row)row.version++;return reply({detail:'Synthetic version conflict'},409);}
  if(body.expected_version && row && body.expected_version!==row.version)return reply({detail:'Expected version mismatch'},409);
  if(path.endsWith('/monitoring-configurations')){row={...body,configuration_id:'3'.repeat(64),version:1};configs.push(row);}
  else if(path.includes('/monitoring-configurations'))Object.assign(row,body.configuration?{configuration:body.configuration}:{status:path.endsWith('/deactivate')?'inactive':'active'},{version:row.version+1});
  else if(path.endsWith('/diagnoses')){condition={...condition,...body,source:'doctor_diagnosis',verification_status:'confirmed',version:1};row=condition;}
  else if(path.includes('/medical-conditions')){Object.assign(condition,body.correction||{},body.clinical_status?{clinical_status:body.clinical_status}:{verification_status:{confirm:'confirmed',correct:'confirmed',reject:'rejected',request_clarification:'needs_clarification'}[body.action]}, {version:condition.version+1});row=condition;}
  else if(path.endsWith('/clinical-notes')){row={...body,note_id:'created',reported_by:'synthetic@example.invalid',version:1};docNotes.push(row);}
  else if(path.includes('/clinical-notes'))Object.assign(row,body,{version:row.version+1});
  else if(path.endsWith('/prescriptions')){row={...medication,...body,medication_id:'4'.repeat(64),category:'doctor_prescribed',verification_status:'doctor_prescribed',version:1};prescriptions.push(row);}
  else if(path.includes('/medication-records'))Object.assign(row,body.medication||{status:body.status},{version:row.version+1});
  const result=JSON.parse(JSON.stringify(row));docReplay.set(key,result);docHistory.push({version:row.version,action:body.action||'update',reason:body.reason,recorded_at:stamp,snapshot:result});
  if(__docMode==='lost'){__docMode='';throw new TypeError('Synthetic lost reply');}
  if(__docMode==='hold'){__docMode='';return new Promise(resolve=>__docPending.push(()=>resolve(reply(result))));}
  return reply(result);
 }
 if(path.includes('/history'))return reply(docHistory.length?docHistory:[{version:1,action:'clarification_response',reason:'Synthetic patient clarification response',recorded_at:stamp,snapshot:condition}]);
 if(path.includes('/monitoring-configurations')){const status=new URLSearchParams(path.split('?')[1]).get('status');return reply(configs.filter(c=>!status||status==='all'||c.status===status));}
 if(path.includes('/medical-conditions'))return reply([condition]);
 if(path.includes('/clinical-notes'))return reply(docNotes.filter(n=>n.visibility!=='author_only'||n.reported_by==='synthetic@example.invalid'));
 if(path.includes('/medication-records')&&!/summary|occurrences|adherence/.test(path))return reply([medication,...prescriptions]);
 return doctorFetch(url,options);
};
