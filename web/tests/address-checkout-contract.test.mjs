import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createCustomerSession } from '../src/features/auth/customer-session.ts';
import {
  checkedAddress,
  checkedAddressPage,
  checkedServiceability,
  checkedDeliveryQuote,
  checkedReceipt,
  checkedAddressInput,
  checkedDraftLocation,
  checkedNote,
  quoteSignature,
  createCheckoutClient,
  CheckoutContractError,
} from '../src/features/checkout/checkout-client.ts';
import {
  freshCheckoutKey,
  newAttempt,
  readPendingAttempt,
  writePendingAttempt,
  clearPendingAttempt,
} from '../src/features/checkout/checkout-client.ts';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const source = p => readFileSync(resolve(root, p), 'utf8');
const address = {
  id: 19,
  label: 'Home',
  recipient_name: 'Test User',
  phone: '+8801712345678',
  address_line1: 'House 4',
  address_line2: null,
  area: 'Central',
  city: 'Dhaka',
  postal_code: '1205',
  delivery_instructions: null,
  is_default: true,
  created_at: '2026-11-20T09:10:00Z',
  updated_at: '2026-11-20T10:20:00Z',
};
const page = {
  data: [address],
  pagination: {
    page: 1,
    page_size: 100,
    total_items: 1,
    total_pages: 1,
    has_next: false,
    has_previous: false,
  },
};
const coverage = {
  data: {
    serviceable: true,
    reason: 'Covered',
    delivery_zone: { id: 3, code: 'DHK', name: 'Dhaka' },
  },
};
const delivery = {
  address_id: 19,
  serviceable: true,
  reason: 'Covered',
  delivery_zone: coverage.data.delivery_zone,
  currency: 'BDT',
  subtotal_amount: '300.00',
  delivery_fee: '50.00',
  total_amount: '350.00',
  minimum_order_amount: '100.00',
  free_delivery_threshold: '1000.00',
  free_delivery_applied: false,
  meets_minimum_order: true,
  can_checkout: true,
  blockers: [],
  priced_at: '2026-11-20T10:30:00Z',
};
const line = {
  variant_id: 20,
  product_id: 11,
  product_name: 'Item',
  variant_name: 'Medium',
  unit_code: 'pc',
  quantity: '2',
  currency: 'BDT',
  unit_price: '150.00',
  line_total: '300.00',
  availability: 'available',
  available_quantity: '50',
};
const cart = {
  cart_id: 5,
  status: 'active',
  currency: 'BDT',
  items: [line],
  subtotal_amount: '300.00',
  can_checkout: true,
  blockers: [],
  priced_at: '2026-11-20T10:31:00Z',
  delivery_fee_included: false,
};
const receipt = {
  order_id: 99,
  order_number: 'COD-TEST',
  status: 'pending',
  payment_method: 'cod',
  payment_status: 'unpaid',
  currency: 'BDT',
  address_id: 19,
  delivery_zone_id: 3,
  subtotal_amount: '300.00',
  delivery_fee: '50.00',
  total_amount: '350.00',
  items: [
    {
      product_name: 'Item',
      variant_name: 'Medium',
      sku: 'X',
      quantity: '2',
      unit_code: 'pc',
      unit_price: '150.00',
      line_total: '300.00',
    },
  ],
  created_at: '2026-11-20T10:32:00Z',
  replayed: false,
};
const customer = { id: 7, full_name: 'Customer', email: 'unit@example.invalid', role: 'customer' };
const response = (status, data) => ({
  status,
  ok: status >= 200 && status < 300,
  headers: { get: () => null },
  text: async () => (data === null ? '' : JSON.stringify(data)),
});
const memoryStore = () => {
  const memory = new Map();
  return {
    getItem: key => memory.get(key) ?? null,
    setItem: (key, value) => memory.set(key, value),
    removeItem: key => memory.delete(key),
    entries: () => memory,
  };
};

test('saved-address contract accepts the actual FastAPI schema, nullable fields and pagination', () => {
  assert.equal(checkedAddress(address).id, 19);
  assert.equal(checkedAddressPage(page).data[0].city, 'Dhaka');
  assert.equal(checkedAddress({ ...address, created_at: '2026-11-20T09:10:00' }).id, 19); // AddressRead has no timezone-aware datetime constraint.
  assert.throws(() => checkedAddress({ ...address, recipient_name: '' }), CheckoutContractError);
  assert.throws(() => checkedAddress({ ...address, created_at: 'today' }), CheckoutContractError);
  assert.throws(
    () => checkedAddressPage({ ...page, data: [address, address] }),
    CheckoutContractError
  );
  assert.throws(
    () => checkedAddressPage({ ...page, pagination: { ...page.pagination, page: 2 } }),
    CheckoutContractError
  );
});

test('address form strips absent/whitespace optional fields and permits server-owned defaults only at create', () => {
  const input = {
    label: '  Home ',
    recipient_name: ' A User ',
    phone: ' +880 17 12345678 ',
    address_line1: '  Road 2 ',
    address_line2: '',
    area: ' Central ',
    city: ' Dhaka ',
    postal_code: '1205',
    delivery_instructions: '  Gate B  ',
    is_default: true,
  };
  const created = checkedAddressInput(input, { create: true });
  assert.equal(created.recipient_name, 'A User');
  assert.equal(created.phone, '+8801712345678');
  assert.equal(created.address_line2, null);
  assert.equal(created.is_default, true);
  const update = { ...input };
  delete update.is_default;
  assert.equal('is_default' in checkedAddressInput(update), false);
  assert.throws(() => checkedAddressInput(input), CheckoutContractError);
  assert.throws(
    () => checkedAddressInput({ ...input, user_id: 7 }, { create: true }),
    CheckoutContractError
  );
  assert.throws(
    () => checkedAddressInput({ ...input, phone: 'abc' }, { create: true }),
    CheckoutContractError
  );
  assert.throws(
    () => checkedAddressInput({ ...input, city: ' ' }, { create: true }),
    CheckoutContractError
  );
  assert.deepEqual(checkedDraftLocation({ city: ' Dhaka ', area: '', postal_code: '' }), {
    city: 'Dhaka',
    area: null,
    postal_code: null,
  });
});

test('serviceability coverage and delivery quote are read-only, non-binding, fail-closed contracts', () => {
  assert.equal(checkedServiceability(coverage).serviceable, true);
  assert.throws(
    () => checkedServiceability({ data: { ...coverage.data, serviceable: false } }),
    CheckoutContractError
  );
  assert.equal(checkedDeliveryQuote(delivery).total_amount, '350.00');
  const out = {
    ...delivery,
    serviceable: false,
    delivery_zone: null,
    delivery_fee: null,
    total_amount: null,
    can_checkout: false,
  };
  assert.equal(checkedDeliveryQuote(out).can_checkout, false);
  assert.throws(
    () => checkedDeliveryQuote({ ...delivery, currency: 'USD' }),
    CheckoutContractError
  );
  assert.throws(
    () => checkedDeliveryQuote({ ...delivery, total_amount: 'NaN' }),
    CheckoutContractError
  );
  assert.throws(() => checkedDeliveryQuote({ ...out, can_checkout: true }), CheckoutContractError);
});

test('COD receipt is server-authored snapshot, never speculative frontend pricing', () => {
  assert.equal(checkedReceipt(receipt).order_number, 'COD-TEST');
  assert.equal(checkedReceipt({ ...receipt, replayed: true }).replayed, true);
  for (const data of [
    { ...receipt, payment_method: 'stripe' },
    { ...receipt, items: [] },
    { ...receipt, total_amount: 350 },
    { ...receipt, order_id: 0 },
  ]) {
    assert.throws(() => checkedReceipt(data), CheckoutContractError);
  }
});

test('address endpoints use authenticated owner paths, correct verbs and pagination', async () => {
  const calls = [];
  const client = createCheckoutClient(async (path, opts = {}) => {
    calls.push([path, opts]);
    if (path.includes('page=')) return page;
    if (path.endsWith('/serviceability') && opts.method === 'POST') return coverage;
    if (path.endsWith('/serviceability')) return coverage;
    if (path.endsWith('/delivery-quote?address_id=19')) return delivery;
    if (opts.method === 'DELETE') return null;
    return { data: address };
  });
  assert.equal((await client.listAddresses())[0].id, 19);
  await client.createAddress({
    label: 'Home',
    recipient_name: 'Test User',
    phone: '01712345678',
    address_line1: 'House 4',
    address_line2: null,
    area: null,
    city: 'Dhaka',
    postal_code: null,
    delivery_instructions: null,
    is_default: false,
  });
  await client.updateAddress(19, { recipient_name: 'User' });
  await client.makeDefault(19);
  await client.checkDraft({ city: 'Dhaka', area: null, postal_code: null });
  await client.checkSaved(19);
  await client.deliveryQuote(19);
  await client.deleteAddress(19);
  assert.deepEqual(
    calls.map(([path, opts]) => [path, opts.method || 'GET']),
    [
      ['/customers/me/addresses?page=1&page_size=100', 'GET'],
      ['/customers/me/addresses', 'POST'],
      ['/customers/me/addresses/19', 'PATCH'],
      ['/customers/me/addresses/19/default', 'PUT'],
      ['/customers/me/addresses/serviceability', 'POST'],
      ['/customers/me/addresses/19/serviceability', 'GET'],
      ['/customers/me/cart/delivery-quote?address_id=19', 'GET'],
      ['/customers/me/addresses/19', 'DELETE'],
    ]
  );
  assert.deepEqual(calls[3][1], { method: 'PUT' });
  assert.equal('is_default' in calls[2][1].body, false);
  assert.equal(JSON.stringify(calls).includes('user_id'), false);
  await assert.rejects(client.deleteAddress(-1), TypeError);
});

test('COD POST has exact address/note body and an unchanged Idempotency-Key; no client totals', async () => {
  const calls = [];
  const client = createCheckoutClient(async (path, options) => {
    calls.push([path, options]);
    return receipt;
  });
  const first = await client.checkout(19, '  leave at door  ', 'eshop-test-retry-key-123');
  const replay = await client.checkout(19, '  leave at door  ', 'eshop-test-retry-key-123');
  assert.equal(first.order_id, replay.order_id);
  assert.deepEqual(calls[0], [
    '/customers/me/checkout',
    {
      method: 'POST',
      headers: { 'Idempotency-Key': 'eshop-test-retry-key-123' },
      body: { address_id: 19, customer_note: 'leave at door' },
    },
  ]);
  assert.deepEqual(calls[1], calls[0]);
  assert.equal(JSON.stringify(calls).includes('subtotal_amount'), false);
  await assert.rejects(client.checkout(0, '', 'correct-key'), TypeError);
  await assert.rejects(client.checkout(19, '', 'bad'), TypeError);
  assert.throws(() => checkedNote('x'.repeat(1001)), CheckoutContractError);
});

test('auth session forwards only validated Idempotency-Key alongside memory-only bearer on POST', async () => {
  const calls = [];
  const session = createCustomerSession(async (path, opts) => {
    calls.push([path, opts]);
    if (path === '/api/v1/auth/refresh') {
      return response(200, { data: { access_token: 'memory-only', user: customer } });
    }
    if (path === '/api/v1/auth/me') return response(200, { data: customer });
    return response(201, receipt);
  });
  await session.bootstrap();
  const client = createCheckoutClient((path, options) => session.request(path, options));
  await client.checkout(19, '', 'eshop-key-12345678');
  const [url, opts] = calls.at(-1);
  assert.equal(url, '/api/v1/customers/me/checkout');
  assert.equal(opts.headers.Authorization, 'Bearer memory-only');
  assert.equal(opts.headers['Idempotency-Key'], 'eshop-key-12345678');
  assert.equal(opts.cache, 'no-store');
  assert.equal(opts.credentials, 'include');
  assert.deepEqual(JSON.parse(opts.body), { address_id: 19, customer_note: null });
  assert.equal('access_token' in session.snapshot(), false);
  await assert.rejects(
    session.request('/customers/me/checkout', { headers: { Authorization: 'malicious' } }),
    TypeError
  );
});

test('quoted item price or zone-fee changes result in a different submission signature', () => {
  const a = quoteSignature(cart, delivery);
  assert.equal(a, quoteSignature({ ...cart, priced_at: '2026-11-20T10:35:00Z' }, delivery));
  assert.notEqual(a, quoteSignature({ ...cart, items: [{ ...line, quantity: '3' }] }, delivery));
  assert.notEqual(a, quoteSignature(cart, { ...delivery, delivery_fee: '60.00' }));
  assert.notEqual(a, quoteSignature(cart, { ...delivery, address_id: 20 }));
  assert.notEqual(a, quoteSignature(cart, { ...delivery, can_checkout: false }));
});

test('pending key survives reload within the same customer tab and is not shown to another account', () => {
  const store = memoryStore();
  const first = newAttempt(
    7,
    19,
    'door',
    quoteSignature(cart, delivery),
    () => 'eshop-uuid-fixed-key-12345'
  );
  writePendingAttempt(store, first);
  assert.deepEqual(readPendingAttempt(store, 7), first);
  assert.equal(readPendingAttempt(store, 8), null);
  assert.equal(store.entries().size, 1);
  assert.ok(!JSON.stringify([...store.entries()]).includes('access_token'));
  clearPendingAttempt(store, 7);
  assert.equal(readPendingAttempt(store, 7), null);
});

test('corrupt pending metadata blocks silent replacement with a new attempt', () => {
  const store = memoryStore();
  store.setItem('smartstock:n06:checkout:7', '{invalid');
  assert.deepEqual(readPendingAttempt(store, 7), { corrupt: true });
  store.setItem(
    'smartstock:n06:checkout:7',
    JSON.stringify({
      ...newAttempt(7, 19, '', 'x', () => 'eshop-uuid-fixed-key-12345'),
      key: 'wrong',
    })
  );
  assert.deepEqual(readPendingAttempt(store, 7), { corrupt: true });
});

test('cryptographic idempotency key rejects insecure contexts', () => {
  assert.equal(freshCheckoutKey({ randomUUID: () => '1234-5678' }), 'eshop-1234-5678');
  assert.throws(() => freshCheckoutKey({}), /secure browser context/);
});

test('checkout UI contains explicit same-key retry, reconciliation, and persisted backend receipt', () => {
  const checkout = source('src/features/checkout/checkout-panel.tsx');
  const addresses = source('src/features/account/addresses-panel.tsx');
  assert.match(checkout, /writePendingAttempt\(store,\s*next\)/);
  assert.match(checkout, /client\.checkout\(attempt\.addressId,\s*attempt\.note,\s*attempt\.key\)/);
  assert.match(checkout, /readPendingAttempt\(store,\s*user\.id\)/);
  assert.match(checkout, /client\.recentOrders\(\)/);
  assert.match(
    checkout,
    /checkoutQuoteMatches\(cart,\s*delivery,\s*latestCart,\s*latestDelivery,\s*selectedId\)/
  );
  assert.match(checkout, /receipt\.order_number/);
  assert.match(checkout, /receipt\.total_amount/);
  assert.doesNotMatch(checkout, /Math\.random|fetch\(|localStorage|discount_amount:/);
  assert.match(addresses, /client\.checkDraft\(/);
  assert.match(addresses, /client\.checkSaved\(/);
  assert.match(addresses, /client\.makeDefault\(/);
  assert.match(addresses, /client\.deleteAddress\(/);
  assert.match(addresses, /client\.updateAddress\(/);
});

test('backend exposes the exact serviceability, delivery quote, and COD-idempotency contracts', () => {
  const prefix = '../backend/app/api/';
  const readBackend = f => readFileSync(resolve(root, prefix + f), 'utf8');
  assert.match(readBackend('customer_addresses.py'), /"\/serviceability"/);
  assert.match(readBackend('customer_addresses.py'), /"\/{address_id}\/default"/);
  assert.match(readBackend('customer_cart.py'), /"\/delivery-quote"/);
  assert.match(readBackend('orders.py'), /Header\(min_length=8, max_length=128/);
  assert.match(readBackend('orders.py'), /"\/checkout"/);
});

test('network-uncertain COD POST can replay only the same persisted key and recover backend receipt', async () => {
  const store = memoryStore();
  const saved = newAttempt(
    7,
    19,
    'leave at gate',
    quoteSignature(cart, delivery),
    () => 'eshop-retry-fixed-key-123'
  );
  writePendingAttempt(store, saved);
  let tries = 0;
  const observed = [];
  const api = createCheckoutClient(async (path, options) => {
    if (path !== '/customers/me/checkout') throw Error('unexpected request');
    tries++;
    observed.push(options);
    if (tries === 1) throw new Error('uncertain response after server commit');
    return { ...receipt, replayed: true };
  });
  await assert.rejects(api.checkout(saved.addressId, saved.note, saved.key), /uncertain response/);
  assert.deepEqual(readPendingAttempt(store, 7), saved);
  const restored = readPendingAttempt(store, 7);
  assert.ok(restored && !('corrupt' in restored));
  const confirmed = await api.checkout(restored.addressId, restored.note, restored.key);
  assert.equal(confirmed.order_number, 'COD-TEST');
  assert.equal(confirmed.replayed, true);
  assert.deepEqual(observed[0], observed[1]);
  clearPendingAttempt(store, 7);
  assert.equal(readPendingAttempt(store, 7), null);
});

test('delivery quote mismatch and malformed recent-order data are never accepted', async () => {
  const wrong = createCheckoutClient(async () => ({ ...delivery, address_id: 200 }));
  await assert.rejects(wrong.deliveryQuote(19), CheckoutContractError);
  const broken = createCheckoutClient(async () => ({
    data: [{ id: 1, order_number: 'N1' }],
    pagination: {},
  }));
  await assert.rejects(broken.recentOrders(), CheckoutContractError);
});
