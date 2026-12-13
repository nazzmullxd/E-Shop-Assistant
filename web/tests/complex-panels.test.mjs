import { indexOfCode, includesCode } from './code.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
const source = name => readFileSync(new URL(`../src/${name}.tsx`, import.meta.url), 'utf8');

test('checkout shares confirmed receipt presentation and completion, keeping persistence before first write and same-key retry', () => {
  const s = source('features/checkout/checkout-panel');
  assert.match(s, /function CheckoutReceipt\(\{\s*receipt\s*\}/);
  assert.match(s, /<CheckoutReceipt receipt=\{receipt\}\s*\/>/);
  assert.equal((s.match(/runAction\(\s*async/g) || []).length, 3);
  assert.match(s, /if\s*\(busy\.current\s*\|\|\s*!ownsResponse\(\)\)\s*return/);
  assert.match(
    s,
    /finally\s*\{\s*busy\.current\s*=\s*false;\s*if\s*\(ownsResponse\(\)\)\s*setPending\(false\);\s*\}/
  );
  assert.equal((s.match(/completeOrder\(\s*result,\s*(?:next|attempt),/g) || []).length, 2);
  assert.equal((s.match(/clearCompletedAttempt\(store,\s*submitted\)/g) || []).length, 1);
  assert.ok(
    indexOfCode(s, 'writePendingAttempt(store,next)') <
      indexOfCode(s, 'await client.checkout(next.addressId,next.note,next.key)')
  );
  assert.match(s, /client\.checkout\(attempt\.addressId,\s*attempt\.note,\s*attempt\.key\)/);
});
test('address coverage checks use the same single-flight lifecycle without clearing saved coverage or reloading the book', () => {
  const s = source('features/account/addresses-panel');
  assert.match(s, /if\s*\(busy\.current\)\s*return false/);
  assert.match(s, /useState<\{\s*id:\s*number\s*\|\s*null\s*\}\s*\|\s*null>\(null\)/);
  assert.doesNotMatch(s, /setEditId|setEditorOpen/);
  assert.match(
    s,
    /if\s*\(mounted\.current\s*&&\s*success\)\s*\{\s*setNotice\(success\);\s*setCoverage\(\{\}\);\s*await load\(false,\s*true\);\s*\}/
  );
  assert.match(s, /checkSaved\s*=\s*\(address:\s*Address\)\s*=>\s*run\(`/);
  assert.match(s, /checkDraft\s*=\s*\(\)\s*=>\s*run\(\s*'draft-coverage'/);
  assert.match(s, /\},\s*undefined,\s*true\s*\);/);
});
test('assistant shares response identity checks and preserves uncertain mutation recovery', () => {
  const s = source('features/assistant/assistant-panel');
  assert.match(
    s,
    /mounted\.current\s*&&\s*currentOwner\.current\s*===\s*owner\s*&&\s*session\.snapshot\(\)\.user\?\.id\s*===\s*owner/
  );
  assert.match(
    s,
    /ownsResponse\(owner\)\s*&&\s*epoch\s*===\s*readEpoch\.current\s*&&\s*currentSelection\.current\s*===\s*selection/
  );
  assert.equal((s.match(/!isCurrentRead\(epoch,\s*ownerId,\s*selectedId\)/g) || []).length, 2);
  for (const kind of ['send', 'delete']) {
    assert.ok(includesCode(s, `reportMutationFailure(error,'${kind}',actionOwner,actionSelected)`));
  }
  assert.match(
    s,
    /if\s*\(isUncertainAssistantMutation\(error\)\)\s*\{\s*setUncertain\(\{\s*kind,\s*selectedId:\s*selection,\s*reviewed:\s*false\s*\}\)/
  );
});
test('inventory shares four read-only report views and three dialog footers without bypassing write guards', () => {
  const s = source('features/inventory/inventory-panel');
  assert.equal((s.match(/<InventoryReport\s+/g) || []).length, 4);
  assert.equal((s.match(/<StockDialogActions\s+/g) || []).length, 3);
  assert.match(s, /if\s*\(loading\s*\|\|\s*error\)\s*\{\s*return <ReportState/);
  assert.match(s, /if\s*\(!report\)\s*return null/);
  assert.match(s, /blocked=\{stockPending\s*\|\|\s*busy\s*\|\|\s*statusUncertain\}/);
  assert.match(s, /if\s*\(writeLock\.current\)\s*return;\s*writeLock\.current\s*=\s*true/);
  assert.equal((s.match(/await runAction\(\s*async\s*\(\)\s*=>/g) || []).length, 3);
  assert.match(s, /finally\s*\{\s*writeLock\.current\s*=\s*false;\s*setBusy\(false\);\s*\}/);
  assert.match(
    s,
    /value=\{statusBatch\}\s+disabled=\{stockPending\s*\|\|\s*busy\s*\|\|\s*statusUncertain\}/
  );
});
test('delivery mutations synchronously lock both paths and retain dual-list reconciliation', () => {
  const s = source('features/orders/manager-delivery-panel');
  assert.match(s, /if\s*\(writeLock\.current\)\s*return false;\s*writeLock\.current\s*=\s*true/);
  assert.equal((s.match(/if\s*\(!beginWrite\(\)\)\s*return/g) || []).length, 2);
  assert.equal((s.match(/finally\s*\{\s*endWrite\(\);\s*\}/g) || []).length, 2);
  assert.match(s, /rechecking\s*&&\s*queue\s*&&\s*!queueLoading\s*&&\s*zones\s*&&\s*!zonesLoading/);
});
test('manager order confirmation always opens with cash confirmation and drafts reset', () => {
  const s = source('features/orders/manager-order-detail');
  const open = s.slice(
    indexOfCode(s, 'const openAction='),
    indexOfCode(s, 'async function submitAction')
  );
  assert.match(
    open,
    /setNote\(''\);\s*setCash\(false\);\s*setCancelReason\(''\);[\s\S]*setAction\(choice\)/
  );
  assert.match(s, /target\s*===\s*'delivered'\s*&&\s*!cash/);
});

test('cart reuses shared modal focus lifecycle while preserving compact alert dialog and initiating button', () => {
  const cart = source('features/cart/cart-panel');
  const dialog = source('components/focused-dialog');
  assert.match(
    cart,
    /useDialogFocus\(\s*dialogRef,\s*closeConfirmation,\s*false,\s*Boolean\(confirmAction\),\s*cancelConfirmRef,\s*confirmTriggerRef\s*\)/
  );
  assert.equal(
    (cart.match(/confirmTriggerRef\.current\s*=\s*event\.currentTarget/g) || []).length,
    2
  );
  assert.doesNotMatch(cart, /ref=\{confirmTriggerRef\}|addEventListener\('keydown'/);
  assert.match(cart, /role="alertdialog"\s+tabIndex=\{-1\}/);
  assert.match(dialog, /useDialogFocus\(dialogRef,\s*onClose,\s*busy\)/);
  assert.match(dialog, /if\s*\(!open\)\s*return/);
  assert.match(dialog, /returnFocus\?\.current\s*\?\?/);
  assert.match(dialog, /initialFocus\?\.current\s*\?\?/);
});
test('inventory search distinguishes unsearched and empty results without a separate searched flag', () => {
  const s = source('features/inventory/inventory-variant-picker');
  assert.match(s, /useState<AdminProduct\[\]\s*\|\s*null>\(null\)/);
  assert.match(s, /items\?\.length\s*===\s*0/);
  assert.match(s, /items\s*&&\s*items\.length\s*>\s*0/);
  assert.match(s, /onSelect\(variant\.id\);\s*setItems\(null\)/);
  assert.doesNotMatch(s, /setSearched|\[searched,/);
});
test('auth screens directly use the shared frame and cart feedback uses a single mutually exclusive state', () => {
  for (const [name, stage] of [
    ['login', 'login'],
    ['register', 'register'],
    ['verification', 'verify'],
  ]) {
    const s = source(`features/auth/${name}-form`);
    assert.ok(includesCode(s, `<AuthFrame audience="customer" stage="${stage}"`));
    assert.doesNotMatch(s, /AuthCard|auth-card/);
  }
  const s = source('features/cart/add-to-cart');
  assert.match(s, /setFeedback\(null\)/);
  assert.match(s, /setFeedback\(\{\s*tone:\s*'success'/);
  assert.match(s, /setFeedback\(\{\s*tone:\s*'danger'/);
  assert.match(s, /role=\{feedback\.tone\s*===\s*'success'\s*\?\s*'status'\s*:\s*'alert'\}/);
  assert.doesNotMatch(s, /setMessage|setError/);
});
