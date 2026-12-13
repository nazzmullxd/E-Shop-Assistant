import { includesCode } from './code.mjs';
import { readStyle, assertStyleOrder } from './styles.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  assistantPrompts,
  confirmedReplyMessage,
  isUncertainAssistantMutation,
  normalizeAssistantMessage,
} from '../src/features/assistant/assistant-client.ts';
const source = path => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const panel = source('src/features/assistant/assistant-panel.tsx');
const history = source('src/features/assistant/assistant-history.tsx');
const composer = source('src/features/assistant/assistant-composer.tsx');
const css = readStyle('account.css');
const messages = [
  { id: 1, role: 'user', content: 'Rice?' },
  { id: 2, role: 'assistant', content: 'Check catalog.' },
  { id: 3, role: 'user', content: 'Rice?' },
  { id: 4, role: 'assistant', content: 'Check catalog.' },
];
const recent = { reply: { answer: 'Check catalog.' }, message: 'Rice?', previousIds: [1, 2] };
test('attaches latest structured details only to a new matching server message pair', () => {
  assert.equal(confirmedReplyMessage(messages.slice(0, 2), recent), null);
  assert.equal(confirmedReplyMessage(messages, recent), 4);
  assert.equal(
    confirmedReplyMessage([...messages, { id: 5, role: 'user', content: 'Other' }], recent),
    4
  );
  assert.equal(confirmedReplyMessage(messages, { ...recent, message: 'different' }), null);
  assert.equal(confirmedReplyMessage(messages, null), null);
});
test('uncertain network, contract and server errors do not permit automatic mutation retry', () => {
  for (const status of [0, 408, 500, 502, 503, undefined]) {
    assert.equal(isUncertainAssistantMutation({ status }), true);
  }
  for (const status of [400, 401, 403, 404, 409, 422, 429]) {
    assert.equal(isUncertainAssistantMutation({ status }), false);
  }
  assert.equal(isUncertainAssistantMutation(null), true);
  assert.match(panel, /composerBlocked\s*=.*!!uncertain/s);
  assert.match(panel, /deleteBlocked:\s*!!uncertain/);
  assert.match(panel, /I reviewed the history/);
  assert.match(panel, /Nothing will be retried\s+automatically/);
});
test('starter prompts satisfy backend validation and only fill the draft', () => {
  assert.equal(assistantPrompts.length, 4);
  for (const prompt of assistantPrompts) {
    assert.equal(normalizeAssistantMessage(prompt.message), prompt.message);
  }
  assert.match(panel, /setDraft\(prompt.message\)/);
  assert.doesNotMatch(panel, /client.send\(prompt/);
});
test('customer account shell and transcript distinguish pending from persisted messages', () => {
  for (const token of [
    'CustomerAccountLayout active="assistant"',
    'role="log"',
    'Not yet confirmed',
    'Waiting for the assistant',
    'confirmedReplyMessage',
    'LatestDetails reply={recent.reply}',
    'backend history limit: 50',
    'latest live reply',
  ]) {
    assert.ok(includesCode(panel, token), token);
  }
  assert.ok(includesCode(panel, 'session.snapshot().user?.id'));
  assert.ok(includesCode(panel, 'selectedId!==-1?client.detail'));
  assert.ok(includesCode(panel, 'Promise.allSettled'));
});
test('history drawer uses native modal, Escape, focus restoration and responsive layout', () => {
  for (const token of [
    'dialog.showModal()',
    'dialog.close()',
    'onCancel=',
    'previous.focus()',
    'aria-labelledby',
    'aria-current=',
    'Load older conversations',
    'deleteBlocked',
  ]) {
    assert.ok(includesCode(history, token), token);
  }
  assert.match(css, /@media\s*\(max-width:\s*900px\)/);
  assert.match(css, /\.ss-chat-sidebar\s*\{\s*display:\s*none/);
  assert.match(css, /prefers-reduced-motion:\s*reduce/);
  assert.match(css, /overflow-wrap:\s*anywhere/);
});
test('composer labels, bounds and read-only scope remain explicit', () => {
  for (const token of [
    'htmlFor="assistant-message"',
    'maxLength={1200}',
    'minLength={3}',
    'aria-describedby',
    'draft.length',
    'Cannot place orders, change addresses or edit inventory',
  ]) {
    assert.ok(includesCode(composer, token), token);
  }
  assert.match(css, /position:\s*sticky;\s*bottom:\s*0/);
  assert.match(css, /min-height:\s*44px/);
  assert.match(panel, /ConfirmationDialog\s+title="Delete conversation\?"/);
  assert.doesNotMatch(panel, /window\.confirm|dangerouslySetInnerHTML|sessionStorage|localStorage/);
});
test('stylesheet is scoped and imported, with no new API or client provider dependency', () => {
  assertStyleOrder('account.css', 'account.css');
  assert.match(css, /\.ss-storefront \.ss-chat-workspace/);
  assert.doesNotMatch(panel, /fetch\(|\/admin\/|\/manager\/|\/checkout\/orders|\/cart\/items/);
});
