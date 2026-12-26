import test from 'node:test';
import assert from 'node:assert/strict';
import { conditionPayload, medicationPayload, createCommand, commandOptions, canEditPersonal, conditionLabel, adherenceLabel, localAIRequest } from '../src/clinicalCommands.js';
import { can } from '../src/permissions.js';
test('patient condition payload excludes doctor fields and uses actual onset key', () => {
  assert.deepEqual(conditionPayload({name:' Knee pain ',verification_status:'confirmed',reported_onset_date:'2026-12-01'}), {name:'Knee pain',description:'',reported_onset_date:'2026-12-01',medical_history:''});
  assert.equal(conditionPayload({name:'Test'}).reported_onset_date,null);
});
test('medication payload is strictly structured and excludes backend ownership fields', () => {
  const base={name:' Test ',form:'tablet',strength:'',strength_unit:'',dose:'1',dose_unit:'tablet',route:'oral',schedule_kind:'as_needed',timezone:'UTC',times:'08:00',weekdays:'1',interval_days:'2',start_date:'2026-12-01',category:'doctor_prescribed',expected_version:99};
  const data=medicationPayload(base);
  assert.equal(data.dose,1); assert.equal(data.strength,null); assert.equal(data.end_date,null);
  assert.deepEqual(data.schedule,{kind:'as_needed',timezone:'UTC',times:[],weekdays:[],interval_days:null});
  assert.equal('category' in data,false); assert.equal('expected_version' in data,false);
  assert.deepEqual(medicationPayload({...base,schedule_kind:'weekly',times:'08:00',weekdays:'0'}).schedule,{kind:'weekly',timezone:'UTC',times:['08:00'],weekdays:[0],interval_days:null});
});
test('personal medication controls reject prescriptions and closed records', () => {
  assert.equal(canEditPersonal({category:'doctor_prescribed',status:'active'},true),false);
  assert.equal(canEditPersonal({category:'self_reported',status:'completed'},true),false);
  assert.equal(canEditPersonal({category:'self_reported',status:'active'},false),false);
  assert.equal(canEditPersonal({category:'self_reported',status:'active'},true),true);
});
test('new clinical grants match backend roles without granting diagnoses or adherence to patients', () => {
  for(const role of ['patient','caregiver','family_member','doctor','admin','technician']) {
    assert.equal(can(role,'conditionReport'),role==='patient');
    assert.equal(can(role,'personalMedication'),['patient','family_member'].includes(role));
  }
  assert.equal(can('patient','diagnosis'),false); assert.equal(can('patient','adherence'),false);
});
test('verification and adherence labels never imply confirmation or missed doses from missing data', () => {
  assert.match(conditionLabel({verification_status:'pending_review'}),/pending review/);
  assert.match(conditionLabel({verification_status:'confirmed',last_review:{action:'correct'}}),/corrected/);
  assert.equal(conditionLabel({}), 'Legacy unverified');
  assert.equal(adherenceLabel('not_recorded'),'Not recorded'); assert.equal(adherenceLabel('missed'),'Missed'); assert.equal(adherenceLabel(null),'Unknown');
});
test('identical mutation retries retain a frozen body and idempotency key', () => {
  const body={expected_version:2,response:'Original'};
  const command=createCommand('/conditions/a/clarifications',body,'synthetic-key-123'); body.response='Edited';
  const first=commandOptions(command,'synthetic-token'), second=commandOptions(command,'synthetic-token');
  first.body.response='Mutated copy'; assert.equal(second.body.response,'Original');
  assert.equal(first.headers['Idempotency-Key'],second.headers['Idempotency-Key']);
  assert.notEqual(createCommand('/new',{}).key,createCommand('/new',{}).key);
});
test('local AI payload cannot enable provider transmission or research inference', () => {
  assert.deepEqual(localAIRequest({question:' Explain ',topic:'pain',days:'7',mode:'provider'}),{question:'Explain',topics:['pain'],days:7,mode:'local'});
});
