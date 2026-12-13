import { includesCode } from './code.mjs';
import { readStyle, assertStyleOrder } from './styles.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
const read = filename => readFile(new URL(`../${filename}`, import.meta.url), 'utf8');

test('cart is a live quote view and keeps the backend as price and stock authority', async () => {
  const s = await read('src/features/cart/cart-panel.tsx');
  for (const token of [
    'client.getQuote()',
    "formatPrice(item.unit_price,'BDT')",
    "formatPrice(item.line_total,'BDT')",
    "formatPrice(quote.subtotal_amount,'BDT')",
    'quote.priced_at',
    'quote.can_checkout',
    'quote.blockers.map',
    'Delivery charges and final availability are confirmed during checkout',
    'Current subtotal',
  ]) {
    assert.ok(includesCode(s, token), token);
  }
  assert.doesNotMatch(s, /Math\.random\(|mockCart|fakePrice|sampleStock|localStorage/);
});

test('cart quantity update preserves exact decimal normalization and server stock checks', async () => {
  const s = await read('src/features/cart/cart-panel.tsx');
  for (const token of [
    "normalizeCartQuantity(drafts[item.variant_id]??'')",
    'Number(quantity)>Number(item.available_quantity)',
    'client.setQuantity(item.variant_id,quantity)',
    'step={step}',
    'validateQuantityDraft',
    'quantityRule',
    "item.availability!=='inactive'&&stock>0",
    'queueCartMutation(()=>',
    'return operation()',
    'await client.getQuote()',
  ]) {
    assert.ok(includesCode(s, token), token);
  }
});

test('destructive cart actions require an accessible confirmation before mutation', async () => {
  const s = await read('src/features/cart/cart-panel.tsx');
  for (const token of [
    "setConfirmAction({kind:'remove',item})",
    "setConfirmAction({kind:'clear'})",
    'role="alertdialog"',
    'aria-modal="true"',
    'aria-labelledby="ss-cart-confirm-title"',
    'useDialogFocus(dialogRef,closeConfirmation,false,Boolean(confirmAction),cancelConfirmRef,confirmTriggerRef)',
    'performConfirmedAction',
    'client.clear()',
    'client.remove(item.variant_id)',
  ]) {
    assert.ok(includesCode(s, token), token);
  }
  assert.doesNotMatch(s, /window\.confirm|addEventListener\('keydown'/);
  const shared = await read('src/components/focused-dialog.tsx');
  for (const token of [
    "event.key==='Escape'",
    "event.key!=='Tab'",
    'initialFocus?.current',
    'returnFocus?.current',
    'sibling.inert=true',
    'if(previous?.isConnected)previous.focus()',
  ]) {
    assert.ok(includesCode(shared, token), token);
  }
  assert.doesNotMatch(s, /ref=\{confirmTriggerRef\}/);
});

test('cart checkout remains unavailable for quote blockers, loading or quote failure', async () => {
  const s = await read('src/features/cart/cart-panel.tsx');
  assert.match(s, /quote\.can_checkout\s*&&\s*!blocked/);
  assert.match(s, /disabled\s+aria-disabled="true"\s*>\s*Continue to checkout/);
  assert.match(s, /Could not load a current cart quote/);
  assert.match(s, /quote\.blockers\.length/);
  assert.match(s, /Your cart meets the current merchandise checks/);
});

test('cart uses responsive line items, live summary and checkout progress without fabricated product media', async () => {
  const s = await read('src/features/cart/cart-panel.tsx');
  for (const token of [
    'ss-flow-progress',
    'ss-cart-item-list',
    'ss-cart-availability',
    'ss-cart-quantity',
    'ss-cart-summary',
    'ss-cart-summary-total',
    'ss-cart-empty',
    'ss-checkout-dialog-backdrop',
  ]) {
    assert.ok(includesCode(s, token), token);
  }
  assert.doesNotMatch(s, /<img|product\.image|image_url/);
});

test('checkout presents saved address selection and backend delivery serviceability', async () => {
  const s = await read('src/features/checkout/checkout-panel.tsx');
  for (const token of [
    'client.listAddresses()',
    'client.deliveryQuote(addressId)',
    'addresses.map(address',
    'checked={selectedId===address.id}',
    'selectAddress(address.id)',
    'delivery.serviceable',
    'delivery.delivery_zone?.name',
    'Manage addresses',
    'Add a delivery address',
  ]) {
    assert.ok(includesCode(s, token), token);
  }
});

test('checkout keeps the stepwise single-page flow, note and explicit COD explanation', async () => {
  const s = await read('src/features/checkout/checkout-panel.tsx');
  for (const token of [
    'ss-flow-progress',
    'ss-checkout-grid',
    'Delivery address',
    'Delivery availability',
    'Delivery instructions',
    'maxLength={1000}',
    'Cash on Delivery',
    'No online payment is collected during checkout',
    'Place Cash on Delivery order',
  ]) {
    assert.ok(includesCode(s, token), token);
  }
  assert.doesNotMatch(s, /sslcommerz|stripe|paypal|payment gateway/i);
});

test('checkout re-fetches cart and delivery quotes and compares signatures before creating a new attempt', async () => {
  const s = await read('src/features/checkout/checkout-panel.tsx');
  for (const token of [
    'client.cartQuote(),client.deliveryQuote(selectedId)',
    'checkoutQuoteMatches(cart,delivery,latestCart,latestDelivery,selectedId)',
    'Your cart or delivery quote changed',
    'const next=newAttempt(user.id,selectedId,note,quoteSignature(latestCart,latestDelivery)!',
    'writePendingAttempt(store,next)',
    'await client.checkout(next.addressId,next.note,next.key)',
  ]) {
    assert.ok(includesCode(s, token), token);
  }
});

test('uncertain checkout preserves same-key retry and recent-order reconciliation without creating another key', async () => {
  const s = await read('src/features/checkout/checkout-panel.tsx');
  for (const token of [
    'readPendingAttempt(store,user.id)',
    'attemptCorrupt',
    'client.checkout(attempt.addressId,attempt.note,attempt.key)',
    'client.recentOrders()',
    'Review recent orders',
    'Retry original request safely',
    'No new idempotency key will be generated',
    'recent-order match alone does not establish',
  ]) {
    assert.ok(includesCode(s, token), token);
  }
  assert.match(
    s,
    /!receipt\s*&&\s*attemptStateLoaded\s*&&\s*!loading\s*&&\s*!attempt\s*&&\s*!attemptCorrupt/
  );
});

test('receipt renders backend-persisted receipt values and order tracking link', async () => {
  const s = await read('src/features/checkout/checkout-panel.tsx');
  for (const token of [
    'receipt.order_number',
    'receipt.status',
    'receipt.payment_status',
    'receipt.created_at',
    'receipt.items.map',
    'receipt.subtotal_amount',
    'receipt.delivery_fee',
    'receipt.total_amount',
    '`/orders/${receipt.order_id}`',
    'persisted checkout snapshot',
  ]) {
    assert.ok(includesCode(s, token), token);
  }
  assert.doesNotMatch(s, /items\.reduce|subtotal_amount\s*\+|delivery_fee\s*\+/);
});

test('scoped styles cover cart, checkout, receipt, confirmation, focus and narrow responsive layouts', async () => {
  const css = readStyle('customer.css');
  for (const token of [
    '.ss-cart-page',
    '.ss-cart-item-list',
    '.ss-cart-summary',
    '.ss-checkout-page',
    '.ss-address-choice-list',
    '.ss-checkout-serviceable',
    '.ss-checkout-summary',
    '.ss-receipt-card',
    '.ss-checkout-uncertain',
    '.ss-checkout-confirm-dialog',
    '@media(max-width:820px)',
    '@media(max-width:600px)',
    '@media(max-width:370px)',
    '@media(prefers-reduced-motion:reduce)',
  ]) {
    assert.ok(includesCode(css, token), token);
  }
  assert.doesNotMatch(css, /(^|})\s*(body|html|:root)\s*\{/);
  assertStyleOrder('customer.css', 'customer.css');
});

test('checkout waits for tab-scoped attempt restoration before exposing a new-order form', async () => {
  const s = await read('src/features/checkout/checkout-panel.tsx');
  assert.match(
    s,
    /const \[recovery,\s*setRecovery\]\s*=\s*useState<\s*CheckoutAttempt\s*\|\s*CorruptCheckoutAttempt\s*\|\s*null\s*\|\s*undefined\s*>\(undefined\)/
  );
  assert.match(s, /const attemptStateLoaded\s*=\s*recovery\s*!==\s*undefined/);
  assert.match(s, /attemptStateLoaded\s*&&\s*selected\s*&&\s*quoteAligned/);
  assert.match(
    s,
    /!receipt\s*&&\s*attemptStateLoaded\s*&&\s*!loading\s*&&\s*!attempt\s*&&\s*!attemptCorrupt/
  );
  assert.match(s, /!receipt\s*&&\s*\(attempt\s*\|\|\s*attemptCorrupt\)/);
});

test('checkout distinguishes an empty address book from an address-list API failure', async () => {
  const s = await read('src/features/checkout/checkout-panel.tsx');
  assert.match(s, /const \[addressesLoaded,\s*setAddressesLoaded\]\s*=\s*useState\(false\)/);
  assert.match(s, /setAddresses\(saved\);\s*setAddressesLoaded\(true\)/);
  assert.match(s, /!addressesLoaded\s*\?\s*\(?\s*<section/);
  assert.match(s, /addressesLoaded\s*&&\s*addresses\.length\s*===\s*0/);
  assert.match(s, /Retry address loading/);
});
