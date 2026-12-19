// Run with `npm run test:unit` (Node >= 22.18 strips TypeScript types natively).
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  EVENT_TIME_ERROR, countEligible, deptSemester, emailRequired, feedbackRequired, fieldProblems, filenameFromDisposition, formatBytes, newEventTimes, nextCheckinEvent, plural,
  stateLabel, testimonialQuote, upcomingEvents, validateEventTimes, wallTime,
} from '../../frontend/ts/admin/format.ts';

test('wallTime shows an instant in the society zone', () => {
  assert.equal(wallTime('2026-12-31T13:00:00.000000Z', 'Asia/Karachi'), '2026-12-31T18:00');
  assert.equal(wallTime('2026-12-31T23:30:00Z', 'UTC'), '2026-12-31T23:30');
  assert.equal(wallTime('2026-12-31T23:30:00Z', 'Not/AZone'), '2026-12-31T23:30'); // bad zone falls back to UTC
  assert.equal(wallTime('garbage', 'UTC'), '');
  assert.equal(wallTime('2026-06-30T20:00:00Z', 'Asia/Karachi'), '2026-07-01T01:00'); // crosses midnight
});

test('validateEventTimes mirrors opens < closes <= starts', () => {
  assert.equal(validateEventTimes('2026-01-01T10:00', '2026-01-02T10:00', '2026-01-03T10:00'), null);
  assert.equal(validateEventTimes('2026-01-01T10:00', '2026-01-03T10:00', '2026-01-03T10:00'), null); // closes == starts is allowed
  assert.equal(validateEventTimes('2026-01-02T10:00', '2026-01-02T10:00', '2026-01-03T10:00'), EVENT_TIME_ERROR); // opens == closes is not
  assert.equal(validateEventTimes('2026-01-01T10:00', '2026-01-04T10:00', '2026-01-03T10:00'), EVENT_TIME_ERROR);
  assert.match(validateEventTimes('', '2026-01-02T10:00', '2026-01-03T10:00'), /all three/);
});

test('newEventTimes gives a valid window', () => {
  const t = newEventTimes(new Date('2026-12-09T10:00:00Z'), 'Asia/Karachi');
  assert.equal(validateEventTimes(t.opens, t.closes, t.starts), null);
});

test('filenameFromDisposition', () => {
  assert.equal(filenameFromDisposition('attachment; filename="registrations-7.csv"', 'x.csv'), 'registrations-7.csv');
  assert.equal(filenameFromDisposition(null, 'x.csv'), 'x.csv');
  assert.equal(filenameFromDisposition('attachment; filename="../..\evil.csv"', 'x.csv').includes('/'), false);
  assert.equal(filenameFromDisposition('attachment; filename=".."', 'x.csv'), 'x.csv');
});

test('countEligible follows the event policy', () => {
  const r = (o) => ({ status: 'confirmed', checked_in_at: null, feedback_sent: false, certificate_id: null, ...o });
  const rows = [r({ checked_in_at: 'x', feedback_sent: true }), r({ checked_in_at: 'x' }), r(), r({ status: 'waitlisted', checked_in_at: 'x', feedback_sent: true }), r({ checked_in_at: 'x', feedback_sent: true, certificate_id: 'C' })];
  assert.equal(countEligible(rows, true, true), 1);
  assert.equal(countEligible(rows, true, false), 2);
  assert.equal(countEligible(rows, false, false), 3);
});

test('testimonialQuote respects the 300 limit', () => {
  assert.equal(testimonialQuote('  Great\n\n talk  '), 'Great talk');
  const long = testimonialQuote('word '.repeat(200));
  assert.ok(long.length <= 300 && long.endsWith('…'));
});

test('small formatters', () => {
  assert.equal(formatBytes(500), '500 B');
  assert.equal(formatBytes(1536), '2 KB');
  assert.equal(formatBytes(5 * 1048576), '5.0 MB');
  assert.equal(plural(1, 'file'), '1 file');
  assert.equal(plural(2, 'file'), '2 files');
});

test('switch rules: feedback requirement needs feedback on; email needs feedback or certificates', () => {
  assert.equal(feedbackRequired({ requires_feedback: true, feedback_enabled: true }), true);
  assert.equal(feedbackRequired({ requires_feedback: true, feedback_enabled: false }), false);
  assert.equal(emailRequired({ feedback_enabled: false, certificates_enabled: false }), false);
  assert.equal(emailRequired({ feedback_enabled: false, certificates_enabled: true }), true);
  assert.equal(emailRequired({ feedback_enabled: true, certificates_enabled: false }), true);
});

test('overview helpers pick upcoming events and the check-in event', () => {
  const now = new Date('2026-06-10T12:00:00Z');
  const ev = (id, iso) => ({ id, starts_at: iso });
  const all = [ev(1, '2026-06-30T10:00:00Z'), ev(2, '2026-05-01T10:00:00Z'), ev(3, '2026-06-10T08:00:00Z'), ev(4, '2026-06-20T10:00:00Z')];
  assert.deepEqual(upcomingEvents(all, now).map((e) => e.id), [4, 1]);
  assert.deepEqual(upcomingEvents(all, now, 1).map((e) => e.id), [4]);
  assert.equal(nextCheckinEvent(all, now).id, 3); // started 4 h ago: check-in may still be open
  assert.equal(nextCheckinEvent([ev(2, '2026-05-01T10:00:00Z')], now), null);
  assert.equal(stateLabel('off'), 'No online registration');
  assert.equal(stateLabel('weird'), 'weird');
});

test('walk-in rows and field errors read cleanly', () => {
  assert.equal(deptSemester('CS', 4), 'CS · 4');
  assert.equal(deptSemester('', null), '- · -');
  assert.equal(fieldProblems('Bad', { email: 'Enter an email.', student_id: 'Enter an email.' }), 'Enter an email.');
  assert.equal(fieldProblems('Bad'), 'Bad');
});
