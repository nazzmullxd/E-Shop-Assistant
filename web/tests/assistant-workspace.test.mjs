import { readStyleSection, assertStyleOrder } from './style-sections.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {assistantPrompts,confirmedReplyMessage,isUncertainAssistantMutation,normalizeAssistantMessage} from '../src/lib/assistant/assistant-client.ts';
const source=path=>readFileSync(new URL(`../${path}`,import.meta.url),'utf8');
const panel=source('src/components/customer/assistant-panel.tsx');
const history=source('src/components/customer/assistant-history.tsx');
const composer=source('src/components/customer/assistant-composer.tsx');
const css=readStyleSection('ui-assistant.css');
const messages=[{id:1,role:'user',content:'Rice?'},{id:2,role:'assistant',content:'Check catalog.'},{id:3,role:'user',content:'Rice?'},{id:4,role:'assistant',content:'Check catalog.'}];
const recent={reply:{answer:'Check catalog.'},message:'Rice?',previousIds:[1,2]};
test('UI13 attaches latest structured details only to a new matching server message pair',()=>{
  assert.equal(confirmedReplyMessage(messages.slice(0,2),recent),null);
  assert.equal(confirmedReplyMessage(messages,recent),4);
  assert.equal(confirmedReplyMessage([...messages,{id:5,role:'user',content:'Other'}],recent),4);
  assert.equal(confirmedReplyMessage(messages,{...recent,message:'different'}),null);
  assert.equal(confirmedReplyMessage(messages,null),null);
});
test('UI13 uncertain network, contract and server errors do not permit automatic mutation retry',()=>{
  for(const status of [0,408,500,502,503,undefined])assert.equal(isUncertainAssistantMutation({status}),true);
  for(const status of [400,401,403,404,409,422,429])assert.equal(isUncertainAssistantMutation({status}),false);
  assert.equal(isUncertainAssistantMutation(null),true);
  assert.match(panel,/composerBlocked=.*!!uncertain/);
  assert.match(panel,/deleteBlocked:!!uncertain/);
  assert.match(panel,/I reviewed the history/);
  assert.match(panel,/Nothing will be retried automatically/);
});
test('UI13 starter prompts satisfy backend validation and only fill the draft',()=>{
  assert.equal(assistantPrompts.length,4);
  for(const prompt of assistantPrompts)assert.equal(normalizeAssistantMessage(prompt.message),prompt.message);
  assert.match(panel,/setDraft\(prompt.message\)/);
  assert.doesNotMatch(panel,/client.send\(prompt/);
});
test('UI13 customer account shell and transcript distinguish pending from persisted messages',()=>{
  for(const token of ['CustomerAccountLayout active="assistant"','role="log"','Not yet confirmed','Waiting for the assistant','confirmedReplyMessage','LatestDetails reply={recent.reply}','backend history limit: 50','latest live reply'])assert.ok(panel.includes(token),token);
  assert.ok(panel.includes('session.snapshot().user?.id'));
  assert.ok(panel.includes('selectedId!==-1?client.detail'));
  assert.ok(panel.includes('Promise.allSettled'));
});
test('UI13 history drawer uses native modal, Escape, focus restoration and responsive layout',()=>{
  for(const token of ['dialog.showModal()','dialog.close()','onCancel=','previous.focus()','aria-labelledby','aria-current=','Load older conversations','deleteBlocked'])assert.ok(history.includes(token),token);
  assert.match(css,/@media\(max-width:900px\)/);
  assert.match(css,/\.ss-chat-sidebar\{display:none/);
  assert.match(css,/prefers-reduced-motion:reduce/);
  assert.match(css,/overflow-wrap:anywhere/);
});
test('UI13 composer labels, bounds and read-only scope remain explicit',()=>{
  for(const token of ['htmlFor="assistant-message"','maxLength={1200}','minLength={3}','aria-describedby','draft.length','Cannot place orders, change addresses or edit inventory'])assert.ok(composer.includes(token),token);
  assert.match(css,/position:sticky;bottom:0/);
  assert.match(css,/min-height:44px/);
  assert.match(panel,/ConfirmationDialog title="Delete conversation\?"/);
  assert.doesNotMatch(panel,/window\.confirm|dangerouslySetInnerHTML|sessionStorage|localStorage/);
});
test('UI13 stylesheet is scoped and imported, with no new API or client provider dependency',()=>{
  assertStyleOrder('ui-account.css','ui-assistant.css');
  assert.match(css,/\.ss-storefront \.ss-chat-workspace/);
  assert.doesNotMatch(panel,/fetch\(|\/admin\/|\/manager\/|\/checkout\/orders|\/cart\/items/);
});
