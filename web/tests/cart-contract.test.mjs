import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { resolve, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  CartContractError,
  normalizeCartQuantity,
  checkedCart,
  checkedQuote,
  cartAvailabilityLabel,
  formatCartQuantity,
  createCartClient,
  queueCartMutation,
} from '../src/features/cart/cart-client.ts';
import { createCustomerSession } from '../src/features/auth/customer-session.ts';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const source = p => readFile(join(root, p), 'utf8');
const line = {
  variant_id: 44,
  product_id: 17,
  product_name: 'Test item',
  variant_name: 'Bag',
  unit_code: 'kg',
  quantity: '1.250',
  currency: 'BDT',
  unit_price: '95.50',
  line_total: '119.38',
  availability: 'available',
  available_quantity: '5.000',
};
const quote = {
  cart_id: 1,
  status: 'active',
  currency: 'BDT',
  items: [line],
  subtotal_amount: '119.38',
  can_checkout: true,
  priced_at: '2026-11-20T10:30:00+00:00',
  blockers: [],
  delivery_fee_included: false,
};
const empty = {
  cart_id: null,
  status: 'active',
  currency: 'BDT',
  items: [],
  subtotal_amount: '0.00',
  can_checkout: false,
  priced_at: '2026-11-20T10:30:00+00:00',
  blockers: [{ code: 'empty_cart', variant_id: null, message: 'Add items.' }],
  delivery_fee_included: false,
};
const getCart = data => {
  const cart = { ...data };
  delete cart.blockers;
  delete cart.delivery_fee_included;
  return cart;
};
const customer = { id: 2, full_name: 'Unit Test', email: 'test@example.invalid', role: 'customer' };
const response = (status, data) => ({
  status,
  ok: status >= 200 && status < 300,
  headers: { get: () => null },
  text: async () => (data === null ? '' : JSON.stringify(data)),
});
const success = data => response(200, { data });

test('strict decimal quantity normalization; never serialize client totals, float, exponent or negative input', () => {
  assert.equal(normalizeCartQuantity('001.250'), '1.25');
  assert.equal(normalizeCartQuantity(' 2 '), '2');
  assert.equal(normalizeCartQuantity('0.001'), '0.001');
  for (const input of [
    '0',
    '0.000',
    '0.0001',
    '1e3',
    '-1',
    '1.1234',
    'NaN',
    '',
    '999999999999.999',
    '1,000',
  ]) {
    assert.throws(() => normalizeCartQuantity(input), CartContractError, input);
  }
  assert.throws(() => normalizeCartQuantity(1), CartContractError);
});

test('accept exact FastAPI CartRead/CartQuote shapes, fractional and empty projections', () => {
  assert.equal(checkedCart(getCart(quote)).can_checkout, true);
  assert.equal(checkedQuote(quote).subtotal_amount, '119.38');
  assert.equal(checkedQuote(empty).cart_id, null);
  assert.equal(formatCartQuantity('1.250'), '1.25');
  assert.equal(cartAvailabilityLabel('out_of_stock'), 'Out of stock');
});

test('cart quote rejects malformed checkout eligibility, blockers, currency and untrusted response fields', () => {
  assert.throws(() => checkedQuote({ ...quote, currency: 'USD' }), CartContractError);
  assert.throws(() => checkedQuote({ ...quote, can_checkout: false }), CartContractError);
  assert.throws(
    () => checkedQuote({ ...quote, items: [{ ...line, availability: 'mystery' }] }),
    CartContractError
  );
  assert.throws(
    () => checkedQuote({ ...quote, items: [{ ...line, quantity: 'NaN' }] }),
    CartContractError
  );
  assert.throws(() => checkedQuote({ ...quote, items: [line, line] }), CartContractError);
  assert.throws(() => checkedQuote({ ...quote, priced_at: 'yesterday' }), CartContractError);
  assert.throws(() => checkedQuote({ ...quote, delivery_fee_included: true }), CartContractError);
  assert.throws(
    () =>
      checkedQuote({
        ...quote,
        can_checkout: false,
        blockers: [{ code: 'out_of_stock', variant_id: 99, message: 'None' }],
      }),
    CartContractError
  );
  const blocked = {
    ...quote,
    can_checkout: false,
    items: [{ ...line, availability: 'insufficient_stock', available_quantity: '0.500' }],
    blockers: [{ code: 'insufficient_stock', variant_id: 44, message: 'Not enough stock.' }],
  };
  assert.equal(checkedQuote(blocked).blockers[0].code, 'insufficient_stock');
});

test('all 5 live cart endpoints use customer-session request; PUT sends exact absolute quantity only', async () => {
  const calls = [];
  const client = createCartClient(async (path, options = {}) => {
    calls.push({ path, options });
    if (path.endsWith('/quote')) return quote;
    return getCart(quote);
  });
  await client.getCart();
  await client.getQuote();
  await client.setQuantity(44, '1.250');
  await client.remove(44);
  await client.clear();
  assert.deepEqual(
    calls.map(x => [x.path, x.options.method || 'GET']),
    [
      ['/customers/me/cart', 'GET'],
      ['/customers/me/cart/quote', 'GET'],
      ['/customers/me/cart/items/44', 'PUT'],
      ['/customers/me/cart/items/44', 'DELETE'],
      ['/customers/me/cart/items', 'DELETE'],
    ]
  );
  assert.deepEqual(calls[2].options.body, { quantity: '1.25' });
  assert.equal(JSON.stringify(calls).includes('unit_price'), false);
  assert.equal(JSON.stringify(calls).includes('subtotal_amount'), false);
  await assert.rejects(client.setQuantity(44, '0'), CartContractError);
  await assert.rejects(client.remove(-4), TypeError);
  assert.equal(calls.length, 5);
});

test('direct cart authentication honors customer role, cookie refresh, memory-only bearer and no-store', async () => {
  const calls = [];
  const session = createCustomerSession(async (path, options) => {
    calls.push([path, options]);
    if (path === '/api/v1/auth/refresh') {
      return success({ access_token: 'only-in-memory', user: customer });
    }
    if (path === '/api/v1/auth/me') return success(customer);
    if (path === '/api/v1/customers/me/cart/quote') return response(200, quote);
    if (path === '/api/v1/customers/me/cart/items/44') return response(200, getCart(quote));
    throw Error(path);
  });
  await session.bootstrap();
  const client = createCartClient((path, options) => session.request(path, options));
  await client.getQuote();
  await client.setQuantity(44, '2');
  assert.equal(calls.length, 4);
  assert.equal(calls[2][1].cache, 'no-store');
  assert.equal(calls[3][1].credentials, 'include');
  assert.equal(calls[3][1].headers.Authorization, 'Bearer only-in-memory');
  assert.deepEqual(JSON.parse(calls[3][1].body), { quantity: '2' });
  assert.equal('access_token' in session.snapshot(), false);
});

test('serialization prevents in-tab lost increments from simultaneous Add-to-Cart controls', async () => {
  let qty = 0;
  const operations = Array.from({ length: 4 }, () =>
    queueCartMutation(async () => {
      const existing = qty;
      await new Promise(resolve => setTimeout(resolve, 3));
      qty = existing + 1;
    })
  );
  await Promise.all(operations);
  assert.equal(qty, 4);
  await assert.rejects(
    queueCartMutation(async () => {
      throw Error('expected');
    }),
    /expected/
  );
  await queueCartMutation(async () => {
    qty++;
  });
  assert.equal(qty, 5);
});

test('screen actually renders backend quote, exact-quantity edits, refresh, blocking and recoverable errors', async () => {
  const page = await source('src/app/(customer)/(protected)/cart/page.tsx');
  const panel = await source('src/features/cart/cart-panel.tsx');
  const purchase = await source('src/features/cart/add-to-cart.tsx');
  assert.match(page, /CartPanel/);
  assert.match(panel, /client\.getQuote\(\)/);
  assert.match(panel, /client\.setQuantity\(item\.variant_id,\s*quantity\)/);
  assert.match(panel, /client\.remove\(item\.variant_id\)/);
  assert.match(panel, /client\.clear\(\)/);
  assert.match(panel, /quote\.can_checkout/);
  assert.match(panel, /quote\.subtotal_amount/);
  assert.match(panel, /quote\.blockers/);
  assert.match(panel, /requestVersion\.current/);
  assert.match(panel, /disabled=\{blocked\}/);
  assert.match(panel, /window\.addEventListener\('focus'/);
  assert.doesNotMatch(panel, /localStorage|sessionStorage|indexedDB|fetch\(/);
  assert.match(purchase, /queueCartMutation/);
  assert.doesNotMatch(purchase, /Full cart management is being migrated/);
});

test('failed and malformed live quote requests fail closed instead of providing made-up totals', async () => {
  const down = createCartClient(async () => {
    throw new Error('temporary API outage');
  });
  await assert.rejects(down.getQuote(), /temporary API outage/);
  const invalid = createCartClient(async () => ({ ...quote, subtotal_amount: 'NaN' }));
  await assert.rejects(invalid.getQuote(), CartContractError);
});

test('backend error on PUT propagates and cannot be treated as successful cart update', async () => {
  const blocked = createCartClient(async path => {
    if (path.endsWith('/quote')) return quote;
    throw new Error('This variant requires a whole-number quantity.');
  });
  await assert.rejects(blocked.setQuantity(44, '1.5'), /whole-number/);
  assert.equal((await blocked.getQuote()).can_checkout, true);
});
