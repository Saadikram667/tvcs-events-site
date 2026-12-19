// Run with `npm run test:unit`. Pure helpers of the media, ideas and site-settings admin tabs.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  IDEA_STATUSES, clampFocus, contactPreview, focusFromPoint, ideaStatusLabel, isPlaceholder, objectPosition, stepFocus,
  validateEmail, validateHttpsUrl, validateInstagram, validateLinkedin,
} from '../../frontend/ts/admin/pure.ts';
import { SITE_VIDEO_MAX_BYTES, backgroundVideoProblem, videoDurationOk } from '../../frontend/ts/media/rules.ts';

test('clampFocus rounds, clamps and falls back to the centre', () => {
  assert.equal(clampFocus(33.4), 33);
  assert.equal(clampFocus(-5), 0);
  assert.equal(clampFocus(140), 100);
  assert.equal(clampFocus(''), 50);
  assert.equal(clampFocus('abc'), 50);
  assert.equal(clampFocus('72'), 72);
  assert.equal(objectPosition(10, 120), '10% 100%');
});

test('focusFromPoint maps a pointer to percentages inside the rectangle', () => {
  const r = { left: 100, top: 50, width: 200, height: 100 };
  assert.deepEqual(focusFromPoint(200, 100, r), { x: 50, y: 50 });
  assert.deepEqual(focusFromPoint(0, 1000, r), { x: 0, y: 100 });
  assert.deepEqual(focusFromPoint(5, 5, { left: 0, top: 0, width: 0, height: 0 }), { x: 50, y: 50 });
});

test('stepFocus follows the arrow keys', () => {
  assert.deepEqual(stepFocus(50, 50, 'ArrowLeft'), { x: 49, y: 50 });
  assert.deepEqual(stepFocus(50, 50, 'ArrowDown', true), { x: 50, y: 60 });
  assert.deepEqual(stepFocus(2, 98, 'ArrowLeft', true), { x: 0, y: 98 });
  assert.deepEqual(stepFocus(5, 5, 'Home'), { x: 50, y: 50 });
  assert.equal(stepFocus(5, 5, 'a'), null);
});

test('link validators accept empty and the documented forms only', () => {
  assert.equal(validateEmail(''), '');
  assert.equal(validateEmail('a@b.co'), '');
  assert.notEqual(validateEmail('a@b'), '');
  assert.notEqual(validateEmail('not an email'), '');
  assert.equal(validateInstagram('@tvcs_society'), '');
  assert.equal(validateInstagram('https://www.instagram.com/tvcs/'), '');
  assert.notEqual(validateInstagram('http://instagram.com/x'), '');
  assert.notEqual(validateInstagram('tvcs'), '');
  assert.equal(validateLinkedin('https://www.linkedin.com/company/tvcs/'), '');
  assert.notEqual(validateLinkedin('https://evil.example/linkedin.com/'), '');
  assert.notEqual(validateLinkedin('@tvcs'), '');
  assert.equal(validateHttpsUrl('https://example.com/watch?v=1'), '');
  assert.notEqual(validateHttpsUrl('http://example.com'), '');
  assert.notEqual(validateHttpsUrl('javascript:alert(1)'), '');
});

test('contactPreview hides empty, placeholder and invalid values', () => {
  assert.equal(isPlaceholder('[email]'), true);
  assert.equal(isPlaceholder(' '), true);
  assert.equal(contactPreview('email', '[Add an email]'), null);
  assert.equal(contactPreview('email', 'bad'), null);
  assert.deepEqual(contactPreview('email', 'hi@example.com'), { label: 'hi@example.com', href: 'mailto:hi@example.com' });
  assert.deepEqual(contactPreview('instagram', '@tvcs'), { label: '@tvcs', href: 'https://www.instagram.com/tvcs/' });
  assert.deepEqual(contactPreview('linkedin', 'https://linkedin.com/company/tvcs'), { label: 'LinkedIn', href: 'https://linkedin.com/company/tvcs' });
  assert.deepEqual(contactPreview('place', 'Room 4'), { label: 'Room 4' });
  assert.equal(contactPreview('place', ''), null);
});

test('idea status labels', () => {
  assert.deepEqual(IDEA_STATUSES.map(ideaStatusLabel), ['New', 'Under Review', 'Planned', 'Archived']);
  assert.equal(ideaStatusLabel('mystery'), 'mystery');
});

test('background clips: at most 5 seconds and 8 MB', () => {
  assert.equal(videoDurationOk(4.9), true);
  assert.equal(videoDurationOk(5), true);
  assert.equal(videoDurationOk(5.04), true); // a "5 s" clip often reports a hair over
  assert.equal(videoDurationOk(5.5), false);
  assert.equal(videoDurationOk(0), false);
  assert.equal(videoDurationOk(NaN), false);
  assert.equal(videoDurationOk(Infinity), false);
  assert.equal(backgroundVideoProblem({ size: 1000 }, 3), '');
  assert.match(backgroundVideoProblem({ size: SITE_VIDEO_MAX_BYTES + 1 }, 3), /8 MB/);
  assert.match(backgroundVideoProblem({ size: 1000 }, 12), /5 seconds/);
  assert.match(backgroundVideoProblem({ size: 1000 }, null), /Could not read/);
});
