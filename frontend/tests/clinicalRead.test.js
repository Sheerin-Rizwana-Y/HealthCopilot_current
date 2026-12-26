import test from 'node:test';
import assert from 'node:assert/strict';
import { recordedNumber, recordedPoints, recordedRange, plotPoints, reportedScore, hasPainSummary, patientPath } from '../src/clinicalRead.js';
test('missing readings never become zero or normal', () => {
  for (const value of [null, undefined, '', '0', NaN, Infinity]) assert.equal(recordedNumber(value), false);
  assert.equal(recordedNumber(0), true);
  assert.deepEqual(recordedPoints([{ value: null, recorded_at: '2026-12-23' }], 'value'), []);
  assert.equal(recordedRange([]), null);
});
test('actual trend values sort chronologically without padding or interpolation', () => {
  const points = recordedPoints([{value:98,recorded_at:'2026-12-23'},{value:null,recorded_at:'2026-12-22'},{value:96,recorded_at:'2026-12-21'},{value:97,recorded_at:'invalid'}], 'value');
  assert.deepEqual(points.map(p=>p.value), [96,98]);
  assert.deepEqual(recordedRange(points), {minimum:96,maximum:98});
});
test('single and equal readings remain visible without invented min/max', () => {
  const point={value:72,at:'2026-12-23T00:00:00Z'};
  assert.deepEqual(plotPoints([point]), [{...point,x:160,y:55}]);
  assert.deepEqual(recordedRange([point,point]), {minimum:72,maximum:72});
});
test('equal timestamps retain distinct reported observations', () => {
  const points=recordedPoints([{pain_score:0,recorded_at:'2026-12-23'},{pain_score:4,recorded_at:'2026-12-23'}],'pain_score');
  assert.equal(points.length,2); assert.equal(plotPoints(points)[1].x,160);
});
test('pain history excludes carried-forward scores and preserves explicit zero', () => {
  assert.equal(reportedScore({pain_score:4,reported_fields:['notes']}),null);
  assert.equal(reportedScore({pain_score:0,reported_fields:['pain_score']}),0);
  assert.equal(reportedScore({pain_score:null,reported_fields:['pain_score']}),null);
  assert.equal(reportedScore({pain_score:3,kind:'created'}),3);
  assert.equal(reportedScore({pain_score:3,kind:'progress'}),null);
});
test('pain summaries are requested only for supported recurring or prolonged pain', () => {
  assert.equal(hasPainSummary({category:'pain',occurrence_pattern:'prolonged'}),true);
  assert.equal(hasPainSummary({category:'pain',occurrence_pattern:'recurring'}),true);
  assert.equal(hasPainSummary({category:'respiratory',occurrence_pattern:'temporary'}),false);
  assert.equal(hasPainSummary({category:'pain',occurrence_pattern:'temporary'}),false);
});
test('measurement series preserves actual values independently of units and versions', () => {
  const v1=recordedPoints([{value:100,measured_at:'2026-12-22'}],'value','measured_at');
  const v2=recordedPoints([{value:5.6,measured_at:'2026-12-23'}],'value','measured_at');
  assert.deepEqual(recordedRange(v1),{minimum:100,maximum:100});
  assert.deepEqual(recordedRange(v2),{minimum:5.6,maximum:5.6});
});
test('patient URL segment remains encoded and cannot inject another endpoint', () => {
  assert.equal(patientPath('a/b?x','symptom-episodes'),'/patients/a%2Fb%3Fx/symptom-episodes');
});
