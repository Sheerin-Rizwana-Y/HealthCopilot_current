import test from 'node:test';
import assert from 'node:assert/strict';
import { episodePayload } from '../src/caregiver.js';
const form = { name: ' Knee pain ', category: 'pain', body_location: 'knee', side: 'left', onset_at: '2026-01-02T10:00', severity: 'mild', occurrence_pattern: 'recurring', notes: '', pain_score: '' };
test('blank pain score is never invented', () => assert.equal('pain_score' in episodePayload(form), false));
test('reported zero is kept', () => assert.equal(episodePayload({ ...form, pain_score: '0' }).pain_score, 0));

import { observationPayload, resolutionPayload, painPayload } from '../src/caregiver.js';
const episode = { episode_id: 'a'.repeat(32), version: 3, status: 'active' };
test('observation updates preserve version, triggers, relief and explicit zero', () => {
  assert.deepEqual(observationPayload({ status: 'worsening', severity: 'severe', pain_score: '0', pain_triggers: ' walking ', relieving_factors: ' rest ', pain_pattern: 'intermittent' }, episode), { expected_version: 3, notes: '', status: 'worsening', severity: 'severe', pain_score: 0, pain_triggers: 'walking', relieving_factors: 'rest', pain_pattern: 'intermittent' });
});
test('improvement never carries an old pain score into a new observation', () => {
  const body = observationPayload({status:'improving', pain_score:''}, {...episode,pain_score:7});
  assert.equal(body.status,'improving'); assert.ok(!('pain_score' in body));
  assert.throws(() => observationPayload({}, episode));
});
test('resolution requires notes and expected version; resolved episodes are terminal', () => {
  assert.deepEqual(resolutionPayload({notes:' Resolved by observation '},episode), {expected_version:3,notes:'Resolved by observation'});
  assert.throws(() => resolutionPayload({notes:''},episode));
  assert.throws(() => observationPayload({notes:'reopen'}, {...episode,status:'resolved'}));
});
test('recurrence links only eligible resolved episodes without creation version fields', () => {
  const previous = {...episode,status:'resolved',resolved_at:'2026-01-01T00:00:00Z'};
  const body = episodePayload({...form,previous_episode_id:episode.episode_id},[previous]);
  assert.equal(body.previous_episode_id,episode.episode_id); assert.equal(body.occurrence_pattern,'recurring'); assert.ok(!('expected_version' in body));
  assert.throws(() => episodePayload({...form,previous_episode_id:episode.episode_id},[]));
  assert.throws(() => episodePayload({...form,previous_episode_id:episode.episode_id},[episode]));
});
test('pain fields reject nonfinite, fractional and unsupported values', () => {
  for (const pain_score of ['Infinity','NaN','1.5','11','-1']) assert.throws(() => painPayload({pain_score}));
  assert.deepEqual(painPayload({pain_score:'  '}),{});
  assert.throws(() => painPayload({pain_pattern:'daily'}));
});

import { measurementPayload } from '../src/caregiver.js';
const config = {configuration_id:'c'.repeat(64),version:4,status:'active',configuration:{category:'periodic_measurement',source:'laboratory',components:[{identifier:'tsh',unit:'mIU/L'},{identifier:'t4',unit:'pmol/L'}]}};
test('measurements use exact configuration snapshot, components, version and source', () => {
  const p=measurementPayload({value_tsh:'0',value_t4:'12.5',measured_at:'2026-01-02T10:00',notes:' actual '},config);
  assert.equal(p.configuration_version,4);assert.equal(p.configuration_id,config.configuration_id);assert.equal(p.source,'laboratory');
  assert.deepEqual(p.values,{tsh:{value:0,unit:'mIU/L'},t4:{value:12.5,unit:'pmol/L'}});assert.equal(p.notes,'actual');
});
test('measurements reject missing or nonfinite components and sensor/inactive configs', () => {
  for(const value_t4 of ['', ' ', 'Infinity', undefined]) assert.throws(()=>measurementPayload({value_tsh:'2',value_t4,measured_at:'2026-01-02T10:00'},config));
  assert.throws(()=>measurementPayload({}, {...config,status:'inactive'}));
  assert.throws(()=>measurementPayload({}, {...config,configuration:{...config.configuration,category:'continuous_sensor'}}));
});
test('single custom measurement has no fabricated glucose or other fields', () => {
  const c={...config,configuration:{...config.configuration,components:[{identifier:'custom_value',unit:'units'}]}};
  assert.deepEqual(Object.keys(measurementPayload({value_custom_value:'3',measured_at:'2026-01-02T10:00'},c).values),['custom_value']);
});

import { adherencePayload, prnPayload } from '../src/caregiver.js';
import { createHash } from 'node:crypto';
const occurrence={occurrence_id:'d'.repeat(64),medication_version:2,scheduled_at:'2026-01-01T08:00:00Z',due:true,adherence_id:null};
test('adherence uses server occurrence identity/version and distinguishes explicit outcomes', () => {
  for(const status of ['taken','missed','skipped','refused']) {
    const p=adherencePayload({status,actual_at:'2026-01-01T08:05',reason:'Observed'},occurrence);
    assert.equal(p.occurrence_id,occurrence.occurrence_id);assert.equal(p.medication_version,2);assert.equal(p.expected_version,0);
    assert.equal('actual_at' in p,status==='taken');
  }
  assert.throws(()=>adherencePayload({status:'not_recorded'},occurrence));
  assert.throws(()=>adherencePayload({status:'taken'},occurrence));
  assert.throws(()=>adherencePayload({status:'skipped'},occurrence));
  assert.throws(()=>adherencePayload({status:'missed'},{...occurrence,due:false}));
});
test('adherence corrections require current version and reason, without overwriting history', () => {
  const p=adherencePayload({status:'refused',reason:'Correcting observation'},{...occurrence,version:3},true);
  assert.deepEqual(p,{status:'refused',reason:'Correcting observation',notes:'',expected_version:3});
  assert.throws(()=>adherencePayload({status:'missed'},{...occurrence,version:3},true));
});
test('PRN identity exactly matches Python JSON spacing and UTC timestamp serialization', async () => {
  const med={medication_id:'f'.repeat(64),version:2,status:'active',schedule:{kind:'as_needed'}};
  for(const [actual_at,stamp] of [['2026-01-01T10:00:00.000Z','2026-01-01T10:00:00+00:00'],['2026-01-01T10:00:00.123Z','2026-01-01T10:00:00.123000+00:00']]) {
    const p=await prnPayload({actual_at},med);
    const expected=createHash('sha256').update(`["${med.medication_id}", 2, "${stamp}", "prn"]`).digest('hex');
    assert.equal(p.occurrence_id,expected);assert.equal(p.status,'taken');assert.equal(p.scheduled_at,null);
  }
  await assert.rejects(prnPayload({actual_at:'2026-01-01T10:00:00Z'},{...med,status:'completed'}));
});
test('PRN correction preserves actual time and permits only Taken', () => {
  const prn={scheduled_at:null,actual_at:'2026-01-01T10:00:00Z',version:1};
  assert.throws(()=>adherencePayload({status:'missed',reason:'test'},prn,true));
  assert.throws(()=>adherencePayload({status:'taken',actual_at:'2026-01-01T11:00:00Z',reason:'test'},prn,true));
  assert.equal(adherencePayload({status:'taken',actual_at:prn.actual_at,reason:'Clarify notes'},prn,true).expected_version,1);
});

import { can, canOpenTab } from '../src/permissions.js';
import { patientPath } from '../src/clinicalRead.js';
test('caregiver presentation grants exclude prescription/diagnosis/contact mutations', () => {
  for(const denied of ['diagnosis','personalMedication','medication','contacts','users','system']) assert.equal(can('caregiver',denied),false);
  for(const allowed of ['adherence','reports','reading']) assert.equal(can('caregiver',allowed),true);
  assert.equal(canOpenTab('caregiver','ai'),true);assert.equal(canOpenTab('admin','ai'),false);
});
test('symptom payloads exclude caller-injected patient, actor, diagnosis and creation-version fields', () => {
  const body=episodePayload({...form,patient_id:'unassigned',reported_by:'other',verification_status:'confirmed',expected_version:20});
  for(const key of ['patient_id','reported_by','verification_status','expected_version']) assert.ok(!(key in body));
  assert.equal(patientPath('assigned/patient','symptom-episodes'),'/patients/assigned%2Fpatient/symptom-episodes');
});
