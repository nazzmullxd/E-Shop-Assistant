import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { quotePresentation } from '../src/features/checkout/checkout-client.ts';
import {
  quantityRule,
  validateQuantityDraft,
  CART_CHANGED_EVENT,
  createCartClient,
} from '../src/features/cart/cart-client.ts';
const read = p => readFile(new URL(`../src/${p}`, import.meta.url), 'utf8');
const cart = { subtotal_amount: '120.00' };
const delivery = { address_id: 7, subtotal_amount: '120.00' };
const base = { busy: false, error: '', cart, delivery, selectedId: 7 };
test('quote freshness differentiates valid, pending, missing, stale and mismatched quotes', () => {
  assert.equal(quotePresentation(base), 'Current');
  assert.equal(quotePresentation({ ...base, busy: true }), 'Updating');
  assert.equal(quotePresentation({ ...base, busy: true, cart: null }), 'Loading');
  assert.equal(quotePresentation({ ...base, error: 'Offline' }), 'Stale');
  assert.equal(quotePresentation({ ...base, error: 'Offline', cart: null }), 'Unavailable');
  assert.equal(quotePresentation({ ...base, delivery: null }), 'Unavailable');
  assert.equal(quotePresentation({ ...base, selectedId: null }), 'Select address');
  assert.equal(quotePresentation({ ...base, selectedId: 8 }), 'Inconsistent');
  assert.equal(
    quotePresentation({ ...base, delivery: { ...delivery, subtotal_amount: '121.00' } }),
    'Inconsistent'
  );
});
const line = { variant_id: 10, unit_code: 'kg', quantity: '1.000', available_quantity: '5.000' };
test('quantity rule only uses exact variant metadata or backend unit restriction', () => {
  assert.equal(quantityRule(line), null);
  assert.equal(quantityRule(line, { id: 10, allow_fractional_quantity: false }), false);
  assert.equal(quantityRule(line, { id: 10, allow_fractional_quantity: true }), true);
  assert.equal(quantityRule(line, { id: 11, allow_fractional_quantity: true }), null);
  assert.equal(quantityRule({ ...line, unit_code: 'piece' }), false);
});
test('quantity validation rejects invalid, excessive and fractional whole-unit drafts and unchanged quantities', () => {
  for (const raw of ['', '0', '-1', '2e1', '1.0001', '6', '1.5']) {
    assert.ok(validateQuantityDraft(raw, line, false).error, raw);
  }
  assert.equal(validateQuantityDraft('1', line, true).changed, false);
  assert.equal(validateQuantityDraft('1.500', line, true).quantity, '1.5');
  assert.equal(validateQuantityDraft('2', line, false).changed, true);
  assert.equal(validateQuantityDraft('1.5', line, null).quantity, '1.5');
});
test('cart invalidation fires only after validated write responses', async () => {
  const original = globalThis.window;
  const bus = new EventTarget();
  globalThis.window = bus;
  let count = 0;
  bus.addEventListener(CART_CHANGED_EVENT, () => count++);
  const payload = {
    cart_id: 1,
    status: 'active',
    currency: 'BDT',
    items: [],
    subtotal_amount: '0.00',
    can_checkout: false,
    priced_at: '2026-11-26T00:00:00Z',
  };
  try {
    const client = createCartClient(async () => payload);
    await client.getCart();
    assert.equal(count, 0);
    await client.clear();
    await client.remove(10);
    await client.setQuantity(10, '2');
    assert.equal(count, 3);
    await assert.rejects(createCartClient(async () => ({})).clear());
    assert.equal(count, 3);
  } finally {
    if (original === undefined) delete globalThis.window;
    else globalThis.window = original;
  }
});
test('presentation and cancellation wiring preserve server authority', async () => {
  const checkout = await read('features/checkout/checkout-panel.tsx');
  assert.match(checkout, /quotePresentation\(/);
  assert.match(checkout, /disabled=\{!ready\}/);
  assert.match(checkout, /!quoteBusy\s*&&\s*!loading\s*&&\s*!error/);
  assert.match(checkout, /checkout-submit-blocker/);
  assert.match(checkout, /beginQuote\(previous,\s*addressId,\s*force\)/);
  const order = await read('features/orders/order-detail-panel.tsx');
  assert.match(order, /uncertainRef\.current\s*\|\|\s*!order/);
  assert.match(order, /version\.current\s*\+=\s*1;\s*setPending/);
  assert.match(order, /uncertainRef\.current\s*=\s*true/);
  assert.match(order, /client\.detail\(orderId\)/);
  assert.match(order, /uncertainRef\.current\s*=\s*false/);
  assert.match(order, /disabled=\{pending\s*\|\|\s*loading\s*\|\|\s*uncertain\s*\|\|\s*blocked\}/);
});
test('same-scope refresh and account isolation', async () => {
  assert.match(await read('features/auth/customer-guard.tsx'), /Fragment key=\{user.id\}/);
  const orders = await read('features/orders/orders-panel.tsx');
  assert.match(orders, /resourceScope\(user\?\.id,\s*page\)/);
  const products = await read('features/catalog/product-admin.tsx');
  assert.match(products, /resourceScope\(user\?\.id,\s*rights,\s*filters,\s*page\)/);
  assert.match(products, /enabled:\s*status\s*===\s*'authenticated'\s*&&\s*canRead/);
  const resource = await read('lib/resource-state.ts');
  assert.match(resource, /stored\?\.scope\s*!==\s*scope/);
  assert.match(
    await read('features/storefront/customer-header.tsx'),
    /cartCount\?\.owner\s*===\s*owner/
  );
});
test('compact cards, image fallback, and semantic confirmation', async () => {
  const cards = await read('features/catalog/cards.tsx');
  assert.doesNotMatch(cards, /ss-storefront-view-details|catalog-product-desc/);
  const media = await read('features/catalog/safe-product-image.tsx');
  assert.match(media, /failed\s*===\s*safeSrc/);
  assert.match(media, /onError/);
  const addresses = await read('features/account/addresses-panel.tsx');
  assert.doesNotMatch(addresses, /New address/);
  assert.match(
    addresses,
    /intent=\{confirmAction.kind\s*===\s*'delete'\s*\?\s*'danger'\s*:\s*'primary'\}/
  );
  assert.match(
    await read('features/catalog/product-details.tsx'),
    /intent=\{confirmPublish\s*\?\s*'primary'\s*:\s*'danger'\}/
  );
  for (const route of ['app/(customer)/error.tsx', 'app/manager/(workspace)/error.tsx']) {
    assert.doesNotMatch(await read(route), /No action was submitted/);
  }
});
