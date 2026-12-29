"""PR11 database-free payload interoperability probes. Never imports the application or database."""
import json, re, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend'))
from app.monitoring_schemas import MonitoringCreate, MonitoringUpdate, MonitoringStatus, validate_parameter
from app.diagnosis_schemas import DiagnosisCreate, Review, StatusChange, NoteCreate, NoteAmend
from app.medication_schemas import PrescriptionCreate, MedicationUpdate, Lifecycle
source=(ROOT/'frontend/tests/doctorCommands.test.js').read_text(encoding='utf-8-sig')
forms='\n'.join(re.findall(r'export const (?:monitoringForm|medicationForm)=.*?;',source)).replace('export ','')
script="import * as d from './frontend/src/doctorCommands.js';\n"+forms+r'''
const items=[];
for(const p of ['weight','hba1c','tsh','t3','t4','custom_lab'])items.push(['MonitoringCreate',d.monitoringPayload({...monitoringForm,parameter_id:p})]);
for(const context of ['fasting','random','post_meal'])items.push(['MonitoringCreate',d.monitoringPayload({...monitoringForm,parameter_id:'glucose',context})]);
const bp={...monitoringForm,parameter_id:'blood_pressure',c0_identifier:'systolic',c0_unit:'mmHg',c1_identifier:'diastolic',c1_name:'Diastolic',c1_unit:'mmHg'};
items.push(['MonitoringCreate',d.monitoringPayload(bp)],['MonitoringUpdate',d.monitoringPayload(bp,{parameter_id:'blood_pressure',context:'default',version:2})],['MonitoringStatus',{expected_version:2}]);
items.push(['DiagnosisCreate',d.diagnosisPayload({name:'Synthetic',reason:'Review',clinical_status:'unknown'})]);
for(const action of ['confirm','reject','correct','request_clarification'])items.push(['Review',d.reviewPayload({action,name:'Synthetic corrected',reason:'Review',ref_0_kind:'condition',ref_0_id:'synthetic',ref_0_version:'1'},{version:1,verification_status:'pending_review',source:'patient_self_report'})]);
items.push(['StatusChange',{expected_version:2,clinical_status:'in_remission',reason:'Review'}]);
items.push(['NoteCreate',d.notePayload({category:'observation',text:'Synthetic',visibility:'author_only'})],['NoteAmend',d.notePayload({category:'follow_up',text:'Synthetic amendment',reason:'Review'},{visibility:'patient',version:2})]);
for(const kind of ['daily','weekly','weekdays','interval','as_needed'])items.push(['PrescriptionCreate',d.prescriptionPayload({...medicationForm,schedule_kind:kind,weekdays:kind==='weekly'?'1':'1,3',interval_days:'2'})]);
items.push(['MedicationUpdate',d.prescriptionUpdate(medicationForm,{version:2,start_date:'2026-12-28',schedule:{timezone:'UTC'}})],['Lifecycle',{expected_version:2,status:'completed',reason:'Review'}]);
console.log(JSON.stringify(items));
'''
items=json.loads(subprocess.check_output(['node','--input-type=module','-e',script],cwd=ROOT,text=True))
for name,body in items:
    model=globals()[name].model_validate(body)
    if name=='MonitoringCreate':validate_parameter(model.parameter_id,model.context,model.configuration)
print(f'{len(items)}/{len(items)} payload schema probes passed; no backend authorization or persistence tested.')
