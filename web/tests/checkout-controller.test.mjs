import { indexOfCode } from './code.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  beginQuote,
  finishQuote,
  emptyQuote,
  checkoutQuoteMatches,
  quoteAlignedFor,
  quotePresentation,
  newAttempt,
  readPendingAttempt,
  writePendingAttempt,
  clearCompletedAttempt,
} from '../src/features/checkout/checkout-client.ts';

const cart = {
  cart_id: 1,
  subtotal_amount: '100.00',
  can_checkout: true,
  items: [
    {
      variant_id: 1,
      quantity: '1',
      unit_price: '100.00',
      line_total: '100.00',
      availability: 'available',
      available_quantity: '5',
    },
  ],
};
const delivery = {
  address_id: 7,
  subtotal_amount: '100.00',
  delivery_zone: { id: 1 },
  delivery_fee: '20.00',
  total_amount: '120.00',
  can_checkout: true,
};
const current = finishQuote(7, cart, delivery);
const store = () => {
  const data = new Map();
  return {
    getItem: key => data.get(key) ?? null,
    setItem: (key, value) => data.set(key, value),
    removeItem: key => data.delete(key),
  };
};

test('checkout quote refresh preserves only same-address data, and address edits force invalidation', () => {
  assert.deepEqual(beginQuote(current, 7), { ...current, busy: true });
  for (const [id, force] of [
    [8, false],
    [7, true],
    [null, false],
  ]) {
    assert.deepEqual(beginQuote(current, id, force), { ...emptyQuote, addressId: id, busy: true });
  }
  assert.equal(quotePresentation({ ...beginQuote(current, 7), selectedId: 7 }), 'Updating');
  assert.equal(quotePresentation({ ...beginQuote(current, 8), selectedId: 8 }), 'Loading');
  assert.equal(quotePresentation({ ...current, error: 'Offline', selectedId: 7 }), 'Stale');
});

test('checkout preflight accepts unchanged authoritative quotes and rejects any unsafe change', () => {
  assert.equal(checkoutQuoteMatches(cart, delivery, cart, delivery, 7), true);
  assert.equal(quoteAlignedFor(cart, delivery, 8), false);
  for (const altered of [
    { ...delivery, address_id: 8 },
    { ...delivery, subtotal_amount: '99.00' },
    { ...delivery, delivery_fee: '21.00', total_amount: '121.00' },
    { ...delivery, delivery_zone: { id: 2 } },
    { ...delivery, can_checkout: false },
  ]) {
    assert.equal(checkoutQuoteMatches(cart, delivery, cart, altered, 7), false);
  }
  for (const altered of [
    { ...cart, can_checkout: false },
    { ...cart, items: [{ ...cart.items[0], available_quantity: '4' }] },
    { ...cart, items: [{ ...cart.items[0], quantity: '2' }] },
  ]) {
    assert.equal(checkoutQuoteMatches(cart, delivery, altered, delivery, 7), false);
  }
});

test('a delayed receipt clears only the same persisted attempt, not a replacement or another owner', () => {
  const storage = store();
  const first = newAttempt(1, 7, '', 'sig', () => 'key-first-123');
  const replacement = newAttempt(1, 7, '', 'sig', () => 'key-second-123');
  const other = newAttempt(2, 7, '', 'sig', () => 'key-other-123');
  writePendingAttempt(storage, first);
  writePendingAttempt(storage, other);
  writePendingAttempt(storage, replacement);
  clearCompletedAttempt(storage, first);
  assert.deepEqual(readPendingAttempt(storage, 1), replacement);
  assert.deepEqual(readPendingAttempt(storage, 2), other);
  clearCompletedAttempt(storage, replacement);
  assert.equal(readPendingAttempt(storage, 1), null);
  assert.deepEqual(readPendingAttempt(storage, 2), other);
});

test('checkout controller rechecks ownership and outstanding storage after preflight before creating a key', () => {
  const s = readFileSync(
    new URL('../src/features/checkout/checkout-panel.tsx', import.meta.url),
    'utf8'
  );
  const place = s.slice(indexOfCode(s, 'const place='), indexOfCode(s, 'const retry='));
  const preflight = indexOfCode(place, 'await Promise.all');
  const owner = indexOfCode(place, 'if(!ownsResponse())return;', preflight);
  const outstanding = indexOfCode(
    place,
    'const outstanding=readPendingAttempt(store,user.id)',
    owner
  );
  const key = indexOfCode(place, 'const next=newAttempt', outstanding);
  const persist = indexOfCode(place, 'writePendingAttempt(store,next)', key);
  const submit = indexOfCode(
    place,
    'await client.checkout(next.addressId,next.note,next.key)',
    persist
  );
  assert.ok(
    preflight >= 0 &&
      owner > preflight &&
      outstanding > owner &&
      key > outstanding &&
      persist > key &&
      submit > persist
  );
  assert.match(s, /session\.snapshot\(\)\.user\?\.id\s*===\s*ownerId/);
  assert.match(s, /const error\s*=\s*actionError\s*\|\|\s*quoteError/);
  assert.match(s, /attemptStateLoaded\s*&&\s*!attempt\s*&&\s*!attemptCorrupt\s*&&\s*!receipt/);
  assert.match(s, /version\s*===\s*quoteVersion\.current/);
  assert.match(place, /quoteVersion\.current\s*\+=\s*1/);
});
