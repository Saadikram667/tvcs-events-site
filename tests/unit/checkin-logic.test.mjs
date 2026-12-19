import test from 'node:test';
import assert from 'node:assert/strict';
import { describeError, describeSuccess, extractToken, shouldProcess } from '../../frontend/ts/checkin/logic.ts';

test('extractToken reads the ticket code from QR or typed text', () => {
  assert.equal(extractToken('TKT-ABCD-EFGH-JKLM-NPQR-STUV'), 'TKT-ABCD-EFGH-JKLM-NPQR-STUV');
  assert.equal(extractToken('  tkt abcd efgh jklm npqr stuv '), 'TKT-ABCD-EFGH-JKLM-NPQR-STUV');
  assert.equal(extractToken('TKT-ABCDEFGHJKLMNPQRSTUV'), 'TKT-ABCD-EFGH-JKLM-NPQR-STUV');
  assert.equal(extractToken('CS-12345'), null);
  assert.equal(extractToken('https://example.com/?x=1'), null);
  assert.equal(extractToken('TKT-ABCD-EFGH'), null);
});

test('shouldProcess debounces repeat scans and in-flight requests', () => {
  const last = { text: 'A', at: 1000 };
  assert.equal(shouldProcess(null, 'A', 1000, false), true);
  assert.equal(shouldProcess(last, 'A', 2000, false), false);
  assert.equal(shouldProcess(last, 'B', 2000, false), true);
  assert.equal(shouldProcess(last, 'A', 5001, false), true);
  assert.equal(shouldProcess(null, 'A', 1000, true), false);
});

test('describeError covers the door states', () => {
  assert.equal(describeError('wrong_event', '').title, 'Wrong event');
  assert.equal(describeError('check_in_not_open', 'm', '1 Jan').tone, 'warn');
  assert.equal(describeError('check_in_closed', 'm').title, 'Check-in has closed');
  assert.equal(describeError('waitlisted', '').tone, 'warn');
  assert.equal(describeError('ticket_not_found', '').title, 'Unknown ticket');
  assert.equal(describeError('zzz', 'server text').detail, 'server text');
});

test('describeSuccess marks repeats', () => {
  const reg = { full_name: 'A B', student_id: 'CS-1', status: 'confirmed', checked_in_at: 'x', event: { id: 1, name: 'E' } };
  assert.equal(describeSuccess({ already_checked_in: true, registration: reg }, '10:00').tone, 'warn');
  assert.equal(describeSuccess({ already_checked_in: false, registration: reg }, '10:00').tone, 'good');
});
