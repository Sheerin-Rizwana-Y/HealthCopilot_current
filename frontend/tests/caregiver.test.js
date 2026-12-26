import test from 'node:test';
import assert from 'node:assert/strict';
import { episodePayload } from '../src/caregiver.js';
const form = { name: ' Knee pain ', category: 'pain', body_location: 'knee', side: 'left', onset_at: '2026-01-02T10:00', severity: 'mild', occurrence_pattern: 'recurring', notes: '', pain_score: '' };
test('blank pain score is never invented', () => assert.equal('pain_score' in episodePayload(form), false));
test('reported zero is kept', () => assert.equal(episodePayload({ ...form, pain_score: '0' }).pain_score, 0));
