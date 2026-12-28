import { conditionPayload, medicationPayload } from './clinicalCommands.js';
export const isDoctor = user => user?.role === 'doctor';
export const canAmendNote = (user, row) => isDoctor(user) && !!user.username && row.reported_by === user.username;
export const canManagePrescription = (user, row) => isDoctor(user) && row.category === 'doctor_prescribed' && row.status === 'active';
export function reviewActions(row) {
  const states = { confirm: ['pending_review','needs_clarification'], reject: ['pending_review','needs_clarification','confirmed'], correct: ['pending_review','needs_clarification','confirmed','rejected'], request_clarification: ['pending_review','rejected'] };
  return Object.keys(states).filter(action => states[action].includes(row.verification_status) && (action !== 'request_clarification' || row.source === 'patient_self_report'));
}
const number = value => { if (value === '' || value == null || !Number.isFinite(Number(value))) throw Error('Number required'); return Number(value); };
export function referencesPayload(f) {
  const refs = [];
  for (let i=0; i<20; i++) if (f[`ref_${i}_id`]?.trim()) {
    const kind=f[`ref_${i}_kind`], version=f[`ref_${i}_version`];
    if (!['symptom_episode','measurement','report','monitoring_configuration','legacy_history','condition'].includes(kind)) throw Error('Unsupported reference');
    const ref={ kind, record_id:f[`ref_${i}_id`].trim() };
    if (version) { ref.version=number(version); if (!['symptom_episode','monitoring_configuration','condition'].includes(kind) || !Number.isInteger(ref.version) || ref.version<1) throw Error('Invalid reference version'); }
    refs.push(ref);
  }
  return refs;
}
export const diagnosisPayload = f => ({...conditionPayload(f), clinical_status:f.clinical_status, reason:f.reason.trim(), references:referencesPayload(f)});
export const reviewPayload = (f,row) => {
  if (!reviewActions(row).includes(f.action)) throw Error('Invalid review');
  return {expected_version:row.version, action:f.action, reason:f.reason.trim(), references:referencesPayload(f), ...(f.action==='correct'?{correction:conditionPayload(f)}:{})};
};
export const notePayload = (f,row) => ({category:f.category, text:f.text.trim(), visibility:row?.visibility || f.visibility, references:referencesPayload(f), ...(row?{expected_version:row.version,reason:f.reason.trim()}:{})});
export const prescriptionPayload = f => ({...medicationPayload(f), prescription_source:f.prescription_source.trim()});
export const prescriptionUpdate = (f,row) => ({expected_version:row.version,reason:f.reason.trim(),medication:{...medicationPayload({...f,start_date:row.start_date,timezone:row.schedule.timezone})}});
export function monitoringPayload(f,row) {
  const components=[];
  const bounds=(i,type)=>{
    const lower=f[`c${i}_${type}_lower`],upper=f[`c${i}_${type}_upper`];
    if (!lower?.trim() && !upper?.trim()) return null;
    const b={lower:lower?.trim()?number(lower):null,upper:upper?.trim()?number(upper):null};
    if(b.lower!=null && b.upper!=null && b.lower>b.upper) throw Error('Unordered bounds'); return b;
  };
  for(let i=0;i<16;i++) if(f[`c${i}_identifier`] !== undefined) components.push({identifier:f[`c${i}_identifier`].trim(),name:f[`c${i}_name`].trim(),unit:f[`c${i}_unit`].trim(),reference_range:bounds(i,'range'),monitoring_thresholds:bounds(i,'threshold')});
  if(!components.length || new Set(components.map(c=>c.identifier)).size!==components.length) throw Error('Unique components required');
  const parameter=row?.parameter_id || f.parameter_id,context=row?.context || f.context;
  if(!['blood_pressure','glucose','hba1c','tsh','t3','t4','weight'].includes(parameter) && !/^custom_[a-z0-9_]+$/.test(parameter)) throw Error('Invalid parameter');
  if(parameter==='glucose'&&!['fasting','random','post_meal'].includes(context)) throw Error('Invalid glucose context');
  if(parameter==='blood_pressure' && (components.length!==2 || !components.some(c=>c.identifier==='systolic') || !components.some(c=>c.identifier==='diastolic') || components[0].unit!==components[1].unit)) throw Error('Blood pressure components');
  if(!parameter.startsWith('custom_')&&parameter!=='blood_pressure'&&components.length!==1) throw Error('Single component required');
  const frequency={kind:f.frequency};
  if(f.frequency==='custom'){frequency.interval=number(f.interval);frequency.interval_unit=f.interval_unit;if(!Number.isInteger(frequency.interval)||frequency.interval<1||frequency.interval>10000)throw Error('Invalid interval');}
  if(f.category==='continuous_sensor'&&f.source!=='device')throw Error('Device source required');
  const configuration={parameter_name:f.parameter_name.trim(),monitoring_reason:f.monitoring_reason.trim(),category:f.category,source:f.source,measurement_type:'numeric',structure:components.length===1?'single':'multi',components,frequency,clinical_instructions:f.clinical_instructions||'',effective_date:f.effective_date};
  return row?{expected_version:row.version,configuration}:{parameter_id:parameter,context,configuration,status:f.status};
}
