import { includesCode } from './code.mjs';
import { readStyle, assertStyleOrder } from './styles.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
const root = new URL('../', import.meta.url);
const read = path => readFile(new URL(path, root), 'utf8');

test('loads authentication styles after the shared base styles', async () => {
  for (const file of ['base.css', 'auth.css']) {
    assert.ok(readStyle(file).length);
  }
  assertStyleOrder('base.css', 'auth.css');
  const css = readStyle('auth.css');
  for (const token of [
    '--ss-ui-canvas',
    '--ss-ui-text',
    '--ss-ui-border',
    '--ss-ui-primary',
    '--ss-ui-focus',
    '--ss-ui-radius-md',
  ]) {
    assert.ok(includesCode(css, token), token);
  }
  assert.match(css, /\.ss-auth-page/);
  assert.match(css, /@media\s*\(max-width:\s*490px\)/);
  assert.match(css, /prefers-reduced-motion/);
});

test('uses dedicated customer authentication chrome without breaking normal navigation', async () => {
  const chrome = await read('src/features/storefront/customer-chrome.tsx');
  const layout = await read('src/app/(customer)/layout.tsx');
  assert.match(layout, /CustomerAuthProvider/);
  assert.match(layout, /CustomerChrome/);
  for (const path of ['/login', '/register', '/verify-email']) {
    assert.ok(includesCode(chrome, path));
  }
  assert.match(chrome, /!standalone\s*\?\s*<CustomerHeader/);
  assert.match(chrome, /!standalone\s*\?\s*<CustomerFooter/);
  assert.match(chrome, /id="main-content"/);
});

test('maintains separate staff and customer layouts with clear navigation', async () => {
  const frame = await read('src/features/auth/auth-frame.tsx');
  assert.match(frame, /audience:\s*'customer'\s*\|\s*'staff'/);
  assert.match(frame, /asMain/);
  assert.match(frame, /ss-auth-form-heading/);
  const manager = await read('src/features/auth/manager-login-form.tsx');
  assert.match(manager, /audience="staff"/);
  assert.match(manager, /session\.login\(username,\s*password\)/);
  assert.match(manager, /safeManagerReturnTo/);
  assert.match(manager, /status\s*===\s*'wrong_role'/);
  assert.match(manager, /status\s*===\s*'forbidden'/);
});

test('preserves customer authentication contracts and safe navigation', async () => {
  const login = await read('src/features/auth/login-form.tsx');
  const register = await read('src/features/auth/register-form.tsx');
  const verify = await read('src/features/auth/verification-form.tsx');
  assert.match(login, /safeCustomerReturnTo/);
  assert.match(login, /session\.login\(email\.trim\(\),\s*password\)/);
  assert.match(register, /session\.request\('\/auth\/customer\/register'/);
  assert.match(register, /password\s*!==\s*confirm/);
  assert.match(register, /password\.length\s*<\s*12/);
  assert.match(verify, /session\.request\('\/auth\/email\/verify'/);
  assert.match(verify, /session\.request\('\/auth\/email\/resend-verification'/);
  assert.match(verify, /window\.history\.replaceState/);
});

test('accessible shared form primitives support hints, errors and password toggling', async () => {
  const forms = await read('src/components/forms.tsx');
  const password = await read('src/features/auth/password-field.tsx');
  assert.match(forms, /aria-describedby/);
  assert.match(forms, /aria-invalid/);
  assert.match(forms, /id=\{id\}/);
  assert.match(forms, /TextareaField/);
  assert.match(password, /aria-pressed=\{visible\}/);
  assert.match(password, /aria-controls=\{id\}/);
  assert.match(password, /type=\{visible\s*\?\s*'text'\s*:\s*'password'\}/);
  assert.match(password, /type="button"/);
});

test('keeps pending / unavailable / validation / verified states visible', async () => {
  const login = await read('src/features/auth/login-form.tsx');
  const register = await read('src/features/auth/register-form.tsx');
  const verify = await read('src/features/auth/verification-form.tsx');
  const staff = await read('src/features/auth/manager-login-form.tsx');
  for (const source of [login, staff]) {
    assert.match(source, /status\s*===\s*'checking'/);
    assert.match(source, /status\s*===\s*'unavailable'/);
    assert.match(source, /disabled=\{busy\s*\|\|\s*status\s*===\s*'checking'\}/);
    assert.match(source, /session\.bootstrap\(\)/);
  }
  assert.match(register, /fieldError/);
  assert.match(register, /Registration does not\s+automatically sign you in/);
  assert.match(verify, /verified/);
  assert.match(verify, /busyAction\s*===\s*'resend'/);
});

test('loading fallbacks preserve layout while waiting for client components', async () => {
  const skeleton = await read('src/features/auth/auth-loading.tsx');
  assert.match(skeleton, /role="status"/);
  assert.match(skeleton, /ss-skeleton/);
  for (const page of [
    'src/app/(customer)/login/page.tsx',
    'src/app/(customer)/verify-email/page.tsx',
    'src/app/manager/login/page.tsx',
  ]) {
    assert.match(await read(page), /AuthLoading/);
  }
});

test('account recovery uses existing backend contracts and keeps session rules server-owned', async () => {
  const files = [
    'src/features/auth/login-form.tsx',
    'src/features/auth/register-form.tsx',
    'src/features/auth/verification-form.tsx',
    'src/features/auth/manager-login-form.tsx',
    'src/features/auth/password-recovery-form.tsx',
  ];
  for (const file of files) {
    const src = await read(file);
    assert.doesNotMatch(src, /localStorage|sessionStorage|document\.cookie|Bearer/);
  }
  const login = await read('src/features/auth/login-form.tsx');
  assert.match(login, /href="\/forgot-password"/);
  const recovery = await read('src/features/auth/password-recovery-form.tsx');
  assert.ok(includesCode(recovery, "'/auth/password/reset'"));
  assert.ok(includesCode(recovery, "'/auth/password/forgot'"));
  assert.ok(includesCode(recovery, 'window.history.replaceState'));
  assert.match(recovery, /new_password: password, confirm_password: confirmation/);
});

test('email verification and resend share pending/error cleanup, but retain separate request contracts', async () => {
  const verify = await read('src/features/auth/verification-form.tsx');
  assert.match(
    verify,
    /if\s*\(busyAction\s*\|\|\s*\(action\s*===\s*'verify'\s*&&\s*!token\)\)\s*return/
  );
  assert.equal((verify.match(/setBusyAction\(null\)/g) || []).length, 1);
  assert.ok(
    includesCode(
      verify,
      "session.request('/auth/email/verify',{auth:false,method:'POST',body:{token}})"
    )
  );
  assert.ok(
    includesCode(
      verify,
      "session.request('/auth/email/resend-verification',{auth:false,method:'POST',body:{email:email.trim()}})"
    )
  );
  assert.ok(includesCode(verify, 'if(verifying){setVerified(true);window.history.replaceState'));
});
