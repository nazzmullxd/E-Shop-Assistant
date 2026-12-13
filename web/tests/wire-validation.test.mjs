import test from 'node:test';
import assert from 'node:assert/strict';
import {
  isRecord,
  isArray,
  isString,
  isNonemptyString,
  isNullableString,
  isPositiveId,
  isNonnegativeInteger,
  isTimestamp,
  isMember,
  isPage,
  isConsistentPage,
  isPositiveQuantity,
  isIdempotencyKey,
} from '../src/lib/wire-validation.ts';
import { checkedOrderPage, OrdersContractError } from '../src/features/orders/orders-client.ts';
import {
  checkedAddressPage,
  checkedServiceability,
  CheckoutContractError,
} from '../src/features/checkout/checkout-client.ts';
import {
  checkedAssistantReply,
  AssistantContractError,
} from '../src/features/assistant/assistant-client.ts';

test('shared guards reject coerced, fractional, unsafe and missing identifiers', () => {
  for (const value of [
    '1',
    0,
    -1,
    1.5,
    NaN,
    Infinity,
    Number.MAX_SAFE_INTEGER + 1,
    null,
    undefined,
    [1],
    true,
  ]) {
    assert.equal(isPositiveId(value), false);
  }
  assert.equal(isPositiveId(1), true);
  assert.equal(isNonnegativeInteger(0), true);
  assert.equal(isNonnegativeInteger('0'), false);
});
test('shared JSON shape, text, enum and timestamp guards retain strict boundaries', () => {
  assert.equal(isRecord({}), true);
  assert.equal(isRecord(null), false);
  assert.equal(isRecord([]), false);
  assert.equal(isArray([]), true);
  assert.equal(isArray({}), false);
  assert.equal(isString(''), true);
  assert.equal(isNonemptyString('  '), false);
  assert.equal(isNullableString(null), true);
  assert.equal(isNullableString(undefined), false);
  assert.equal(isMember(new Set(['pending']), ['pending']), false);
  assert.equal(isMember(new Set(['pending']), 'pending'), true);
  assert.equal(isTimestamp('2026-11-20T10:00:00+06:00'), true);
  assert.equal(isTimestamp('2026-11-20T10:00:00'), false);
  assert.equal(isTimestamp(['2026-11-20T10:00:00Z']), false);
});
test('customer order and checkout contracts fail with domain errors on malformed payloads', () => {
  for (const input of [null, undefined, [], 1, 'text', {}]) {
    assert.throws(() => checkedOrderPage(input), OrdersContractError);
    assert.throws(() => checkedAddressPage(input), CheckoutContractError);
    assert.throws(() => checkedServiceability(input), CheckoutContractError);
  }
  const page = {
    data: [],
    pagination: {
      page: 1,
      page_size: 20,
      total_items: 0,
      total_pages: 0,
      has_next: false,
      has_previous: false,
    },
  };
  assert.deepEqual(checkedOrderPage(page), page);
  assert.deepEqual(checkedAddressPage(page), page);
  for (const parse of [checkedOrderPage, checkedAddressPage]) {
    assert.throws(() => parse({ ...page, pagination: { ...page.pagination, total_items: '0' } }));
  }
});
test('assistant rejects array currencies instead of coercing them into valid ISO codes', () => {
  const variant = {
    id: 1,
    name: 'Bag',
    price: '10.00',
    currency: 'BDT',
    available_quantity: '1',
    is_available: true,
  };
  const product = {
    product_id: 1,
    name: 'Rice',
    slug: 'rice',
    brand: null,
    category: null,
    description: null,
    variants: [variant],
  };
  const order = {
    order_number: 'A1',
    status: 'pending',
    payment_status: 'unpaid',
    total_amount: '10.00',
    currency: 'BDT',
    created_at: '2026-11-20T10:00:00Z',
  };
  const reply = {
    conversation_id: 1,
    created_conversation: true,
    daily_requests_remaining: null,
    hourly_requests_remaining: null,
    answer: 'Rice',
    intent: 'product_discovery',
    products: [product],
    order,
    sources: [],
    response_mode: 'grounded_fallback',
    provider_status: 'unavailable',
  };
  assert.deepEqual(checkedAssistantReply(reply), reply);
  assert.throws(
    () =>
      checkedAssistantReply({
        ...reply,
        products: [{ ...product, variants: [{ ...variant, currency: ['BDT'] }] }],
      }),
    AssistantContractError
  );
  assert.throws(
    () => checkedAssistantReply({ ...reply, order: { ...order, currency: ['BDT'] } }),
    AssistantContractError
  );
});

test('shared page shape and strict arithmetic retain distinct contracts', () => {
  const empty = {
    data: [],
    pagination: {
      page: 1,
      page_size: 20,
      total_items: 0,
      total_pages: 0,
      has_next: false,
      has_previous: false,
    },
  };
  assert.equal(isPage(empty), true);
  assert.equal(isConsistentPage(empty), true);
  const malformed = { ...empty, pagination: { ...empty.pagination, page_size: '20' } };
  assert.equal(isPage(malformed), false);
  const inconsistent = { ...empty, pagination: { ...empty.pagination, total_pages: 3 } };
  assert.equal(isPage(inconsistent), true);
  assert.equal(isConsistentPage(inconsistent), false);
  assert.throws(() => checkedOrderPage(inconsistent), OrdersContractError);
  assert.deepEqual(checkedAddressPage(inconsistent), inconsistent);
});
test('shared positive quantities and idempotency keys retain exact input rules', () => {
  for (const value of ['1', '0001.001', '0.001', '999999999999.999']) {
    assert.equal(isPositiveQuantity(value), true);
  }
  for (const value of [1, '0', '0.000', '1e3', '1.0001', '-1', '1234567890123', ' 1']) {
    assert.equal(isPositiveQuantity(value), false);
  }
  for (const key of ['a1234567', 'a._:-123', 'a'.repeat(128)]) {
    assert.equal(isIdempotencyKey(key), true);
  }
  for (const key of ['a123456', 'a'.repeat(129), '_1234567', 'a 123456', ['a1234567'], null]) {
    assert.equal(isIdempotencyKey(key), false);
  }
});
