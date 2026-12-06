import { readStyleSection, assertStyleOrder } from './style-sections.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {join} from 'node:path';
const root=new URL('../',import.meta.url);
const read=(path)=>readFile(new URL(path,root),'utf8');

test('UI01 loads a scoped foundation after preserved legacy CSS',async()=>{
  for(const file of ['storefront-theme.css','app.css','manager.css','migration.css','ui-foundation.css']) assert.ok(readStyleSection(file).length);
  assertStyleOrder('migration.css','ui-foundation.css');
  const css=readStyleSection('ui-foundation.css');
  for(const token of ['--ss-ui-canvas','--ss-ui-text','--ss-ui-border','--ss-ui-primary','--ss-ui-focus','--ss-ui-radius-md']) assert.ok(css.includes(token),token);
  assert.match(css,/\.ss-auth-page/);
  assert.match(css,/@media\(max-width:490px\)/);
  assert.match(css, /prefers-reduced-motion/);
});

test('UI01 uses dedicated customer authentication chrome without breaking normal navigation',async()=>{
  const chrome=await read('src/components/customer/customer-chrome.tsx');
  const layout=await read('src/app/(customer)/layout.tsx');
  assert.match(layout,/CustomerAuthProvider/);
  assert.match(layout,/CustomerChrome/);
  for(const path of ['/login','/register','/verify-email'])assert.ok(chrome.includes(path));
  assert.match(chrome,/!standalone\?<CustomerHeader/);
  assert.match(chrome,/!standalone\?<CustomerFooter/);
  assert.match(chrome,/id="main-content"/);
});

test('UI01 maintains separate staff and customer layouts with clear navigation',async()=>{
  const frame=await read('src/components/shared/auth-frame.tsx');
  assert.match(frame,/audience:'customer'\|'staff'/);
  assert.match(frame,/asMain/);
  assert.match(frame,/ss-auth-form-heading/);
  const manager=await read('src/components/manager/manager-login-form.tsx');
  assert.match(manager,/audience="staff"/);
  assert.match(manager,/session\.login\(username,password\)/);
  assert.match(manager,/safeManagerReturnTo/);
  assert.match(manager,/status==='wrong_role'/);
  assert.match(manager,/status==='forbidden'/);
});

test('UI01 preserves customer authentication contracts and safe navigation',async()=>{
  const login=await read('src/components/customer/login-form.tsx');
  const register=await read('src/components/customer/register-form.tsx');
  const verify=await read('src/components/customer/verification-form.tsx');
  assert.match(login,/safeCustomerReturnTo/);
  assert.match(login,/session\.login\(email\.trim\(\),password\)/);
  assert.match(register,/session\.request\('\/auth\/customer\/register'/);
  assert.match(register,/password!==confirm/);
  assert.match(register,/password\.length<12/);
  assert.match(verify,/session\.request\('\/auth\/email\/verify'/);
  assert.match(verify,/session\.request\('\/auth\/email\/resend-verification'/);
  assert.match(verify,/window\.history\.replaceState/);
});

test('UI01 accessible shared form primitives support hints, errors and password toggling',async()=>{
  const forms=await read('src/components/shared/forms.tsx');
  const password=await read('src/components/shared/password-field.tsx');
  assert.match(forms,/aria-describedby/);
  assert.match(forms,/aria-invalid/);
  assert.match(forms,/id=\{id\}/);
  assert.match(forms,/TextareaField/);
  assert.match(password,/aria-pressed=\{visible\}/);
  assert.match(password,/aria-controls=\{id\}/);
  assert.match(password,/type=\{visible\?'text':'password'\}/);
  assert.match(password,/type="button"/);
});

test('UI01 keeps pending / unavailable / validation / verified states visible',async()=>{
  const login=await read('src/components/customer/login-form.tsx');
  const register=await read('src/components/customer/register-form.tsx');
  const verify=await read('src/components/customer/verification-form.tsx');
  const staff=await read('src/components/manager/manager-login-form.tsx');
  for(const source of [login,staff]){
    assert.match(source,/status==='checking'/);
    assert.match(source,/status==='unavailable'/);
    assert.match(source,/disabled=\{busy\|\|status==='checking'\}/);
    assert.match(source,/session\.bootstrap\(\)/);
  }
  assert.match(register,/fieldError/);
  assert.match(register,/Registration does not automatically sign you in/);
  assert.match(verify,/verified/);
  assert.match(verify,/busyAction==='resend'/);
});

test('UI01 loading fallbacks preserve layout while waiting for client components',async()=>{
  const skeleton=await read('src/components/shared/auth-loading.tsx');
  assert.match(skeleton,/role="status"/);
  assert.match(skeleton,/ss-skeleton/);
  for(const page of ['src/app/(customer)/login/page.tsx','src/app/(customer)/verify-email/page.tsx','src/app/manager/login/page.tsx']){
    assert.match(await read(page),/AuthLoading/);
  }
});

test('account recovery uses existing backend contracts and keeps session rules server-owned',async()=>{
  const files=['src/components/customer/login-form.tsx','src/components/customer/register-form.tsx','src/components/customer/verification-form.tsx','src/components/manager/manager-login-form.tsx','src/components/customer/password-recovery-form.tsx'];
  for(const file of files){const src=await read(file);assert.doesNotMatch(src,/localStorage|sessionStorage|document\.cookie|Bearer/);}
  const login=await read('src/components/customer/login-form.tsx');
  assert.match(login,/href="\/forgot-password"/);
  const recovery=await read('src/components/customer/password-recovery-form.tsx');
  assert.ok(recovery.includes("'/auth/password/reset'"));
  assert.ok(recovery.includes("'/auth/password/forgot'"));
  assert.ok(recovery.includes('window.history.replaceState'));
  assert.match(recovery,/new_password: password, confirm_password: confirmation/);
});

test('R29 email verification and resend share pending/error cleanup, but retain separate request contracts',async()=>{
  const verify=await read('src/components/customer/verification-form.tsx');
  assert.match(verify,/if\(busyAction\|\|\(action==='verify'&&!token\)\)return/);
  assert.equal((verify.match(/setBusyAction\(null\)/g)||[]).length,1);
  assert.match(verify,/session.request\('\/auth\/email\/verify',\{auth:false,method:'POST',body:\{token\}\}\)/);
  assert.match(verify,/session.request\('\/auth\/email\/resend-verification',\{auth:false,method:'POST',body:\{email:email.trim\(\)\}\}\)/);
  assert.match(verify,/if\(verifying\)\{setVerified\(true\);window.history.replaceState/);
});
