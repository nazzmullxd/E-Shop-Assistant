import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  OrdersContractError,
  checkedOrderPage,
  checkedOrderDetail,
  checkedTracking,
  checkedTrackingForOrder,
  createOrdersClient,
  orderStatusLabel,
  canRequestCancellation,
} from '../src/features/orders/orders-client.ts';
import { createCustomerSession } from '../src/features/auth/customer-session.ts';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const source = file => readFileSync(resolve(root, file), 'utf8');
const time = '2026-11-20T10:00:00+00:00';
const item = {
  id: 51,
  product_name: 'Item One',
  variant_name: '500 g',
  sku: 'SKU-5',
  unit_code: 'kg',
  package_content: 'Pack 1',
  quantity: '1.250',
  unit_price: '200.00',
  line_total: '250.00',
};
const summary = {
  id: 78,
  order_number: 'ORD-TEST-78',
  status: 'pending',
  payment_method: 'cod',
  payment_status: 'unpaid',
  paid_amount: '0.00',
  subtotal_amount: '250.00',
  discount_amount: '0.00',
  delivery_fee: '50.00',
  total_amount: '300.00',
  currency: 'BDT',
  created_at: time,
  updated_at: time,
  items: [item],
};
const order = {
  ...summary,
  address_id: 5,
  delivery_zone_id: 7,
  recipient_name: 'Sample Recipient',
  recipient_phone: '01700000000',
  address_line1: 'Road 1',
  address_line2: null,
  area: 'Central',
  city: 'Dhaka',
  postal_code: null,
  delivery_instructions: null,
  customer_note: 'Ring bell',
  cancelled_at: null,
  status_history: [{ old_status: null, new_status: 'pending', note: null, created_at: time }],
};
const page = {
  data: [summary],
  pagination: {
    page: 1,
    page_size: 10,
    total_items: 1,
    total_pages: 1,
    has_next: false,
    has_previous: false,
  },
};
const track = {
  order_id: 78,
  order_number: 'ORD-TEST-78',
  status: 'pending',
  payment_method: 'cod',
  payment_status: 'unpaid',
  delivery_fee: '50.00',
  total_amount: '300.00',
  currency: 'BDT',
  placed_at: time,
  last_updated_at: time,
  events: [{ previous_status: null, status: 'pending', note: null, occurred_at: time }],
};
const wrap = value => ({ data: value });
function response(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => null },
    text: async () => JSON.stringify(body),
  };
}

// All names, amounts and dates here are test-only fixtures. Production has no seeds.
test('validated customer order page retains complete backend money/items and pagination', () => {
  assert.equal(checkedOrderPage(page).data[0].total_amount, '300.00');
  assert.equal(checkedOrderPage(page).data[0].items[0].quantity, '1.250');
  for (const status of [
    'unpaid',
    'pending',
    'pending_review',
    'paid',
    'partially_paid',
    'failed',
    'cancelled',
    'refund_pending',
    'partially_refunded',
    'refunded',
  ]) {
    assert.equal(
      checkedOrderPage({ ...page, data: [{ ...summary, payment_status: status }] }).data[0]
        .payment_status,
      status
    );
  }
  const empty = {
    data: [],
    pagination: {
      page: 1,
      page_size: 10,
      total_items: 0,
      total_pages: 0,
      has_next: false,
      has_previous: false,
    },
  };
  assert.equal(checkedOrderPage(empty).pagination.total_pages, 0);
  const beyond = {
    data: [],
    pagination: {
      page: 3,
      page_size: 10,
      total_items: 11,
      total_pages: 2,
      has_next: false,
      has_previous: true,
    },
  };
  assert.deepEqual(checkedOrderPage(beyond), beyond);
});

test('orders list rejects invalid totals, duplicate items, currencies, timestamp, and inconsistent pagination', () => {
  const corrupt = [
    { ...summary, total_amount: 300 },
    { ...summary, total_amount: 'NaN' },
    { ...summary, currency: 'USD' },
    { ...summary, created_at: 'yesterday' },
    { ...summary, items: [item, { ...item }] },
    { ...summary, items: [{ ...item, quantity: '-1' }] },
    { ...summary, status: 'invented' },
    { ...summary, paid_amount: null },
  ];
  for (const value of corrupt) {
    assert.throws(() => checkedOrderPage({ ...page, data: [value] }), OrdersContractError);
  }
  for (const pagination of [
    { ...page.pagination, has_next: true },
    { ...page.pagination, total_pages: 9 },
    { ...page.pagination, page: 0 },
    { ...page.pagination, total_items: -1 },
  ]) {
    assert.throws(() => checkedOrderPage({ ...page, pagination }), OrdersContractError);
  }
});

test('detail includes immutable address, item, payment, and ordered status-history snapshots', () => {
  const data = checkedOrderDetail(wrap(order));
  assert.equal(data.address_line1, 'Road 1');
  assert.equal(data.items[0].unit_price, '200.00');
  assert.equal(data.status_history[0].new_status, 'pending');
  for (const malformed of [
    { ...order, status_history: [{ ...order.status_history[0], new_status: 'delivered???' }] },
    { ...order, address_line1: '' },
    { ...order, recipient_phone: undefined },
    { ...order, cancelled_at: 'bad' },
  ]) {
    assert.throws(() => checkedOrderDetail(wrap(malformed)), OrdersContractError);
  }
});

test('tracking rejects mixed up order IDs/snapshots and keeps backend status events', () => {
  assert.equal(checkedTracking(wrap(track)).events[0].status, 'pending');
  assert.deepEqual(checkedTrackingForOrder(track, order), track);
  for (const wrong of [
    { ...track, order_id: 79 },
    { ...track, total_amount: '330.00' },
    { ...track, delivery_fee: '20.00' },
    { ...track, order_number: 'DIFFERENT' },
  ]) {
    assert.throws(() => checkedTrackingForOrder(wrong, order), OrdersContractError);
  }
  assert.throws(
    () => checkedTracking(wrap({ ...track, events: [{ ...track.events[0], status: 'surprise' }] })),
    OrdersContractError
  );
  // A concurrent manager update can legitimately make detail and tracking statuses differ.
  assert.equal(
    checkedTrackingForOrder({ ...track, status: 'confirmed' }, order).status,
    'confirmed'
  );
});

test('customer order client uses exact owner-scoped API paths, verbs and one page size', async () => {
  const calls = [];
  const client = createOrdersClient(async (path, options) => {
    calls.push([path, options]);
    if (path.includes('?page=')) return page;
    if (path.endsWith('/tracking')) return wrap(track);
    if (path.endsWith('/cancel')) {
      return wrap({ ...order, status: 'cancelled', cancelled_at: time });
    }
    return wrap(order);
  });
  assert.equal((await client.list()).data.length, 1);
  assert.equal((await client.detail(78)).id, 78);
  assert.equal((await client.tracking(78)).order_id, 78);
  assert.equal((await client.cancel(78)).status, 'cancelled');
  assert.deepEqual(calls, [
    ['/customers/me/orders?page=1&page_size=10', undefined],
    ['/customers/me/orders/78', undefined],
    ['/customers/me/orders/78/tracking', undefined],
    ['/customers/me/orders/78/cancel', { method: 'POST' }],
  ]);
  assert.doesNotMatch(JSON.stringify(calls), /customer_id|paid_amount|total_amount|reason|user_id/);
});

test('mismatched order/response IDs and fabricated cancellation are rejected', async () => {
  const mismatch = createOrdersClient(async path =>
    path.includes('?page=')
      ? { ...page, pagination: { ...page.pagination, page: 2 } }
      : path.endsWith('/tracking')
        ? wrap({ ...track, order_id: 99 })
        : wrap({ ...order, id: 99 })
  );
  await assert.rejects(mismatch.list(), OrdersContractError);
  await assert.rejects(mismatch.detail(78), OrdersContractError);
  await assert.rejects(mismatch.tracking(78), OrdersContractError);
  await assert.rejects(mismatch.cancel(78), OrdersContractError);
  const unchanged = createOrdersClient(async () => wrap(order));
  await assert.rejects(unchanged.cancel(78), /not confirmed cancellation/i);
});

test('invalid IDs/pages fail locally without sending requests', async () => {
  let called = false;
  const client = createOrdersClient(async () => {
    called = true;
    return page;
  });
  for (const bad of [0, -1, 1.5, '78', Number.MAX_SAFE_INTEGER + 1]) {
    await assert.rejects(client.detail(bad), TypeError);
    await assert.rejects(client.tracking(bad), TypeError);
    await assert.rejects(client.cancel(bad), TypeError);
  }
  for (const bad of [0, -5, '1', 1000001]) await assert.rejects(client.list(bad), TypeError);
  assert.equal(called, false);
});

test('404 and 403 owner-denied results are not turned into an empty or invented order', async () => {
  const denied = createOrdersClient(async () => {
    throw Object.assign(new Error('Not found'), { status: 404 });
  });
  await assert.rejects(denied.detail(78), { status: 404 });
  await assert.rejects(denied.tracking(78), { status: 404 });
  await assert.rejects(denied.cancel(78), { status: 404 });
  const forbidden = createOrdersClient(async () => {
    throw Object.assign(new Error('Not allowed'), { status: 403 });
  });
  await assert.rejects(forbidden.detail(78), { status: 403 });
});

test('pending-only cancellation selector follows server-owned order status', () => {
  assert.equal(canRequestCancellation(order), true);
  assert.equal(canRequestCancellation({ ...order, status: 'confirmed' }), false);
  assert.equal(canRequestCancellation({ ...order, status: 'cancelled' }), false);
  assert.equal(canRequestCancellation(null), false);
  assert.equal(orderStatusLabel('out_for_delivery'), 'Out for delivery');
  assert.equal(orderStatusLabel('something-new'), 'Status unavailable');
});

test('authenticated customer session attaches bearer to orders; client never receives token', async () => {
  const calls = [];
  const customer = {
    id: 6,
    full_name: 'Mock Buyer',
    email: 'buyer@example.test',
    role: 'customer',
  };
  const session = createCustomerSession(async (path, options) => {
    calls.push([path, options]);
    if (path === '/api/v1/auth/refresh') {
      return response(200, { data: { access_token: 'token-stays-in-memory', user: customer } });
    }
    if (path === '/api/v1/auth/me') return response(200, { data: customer });
    if (path.endsWith('?page=1&page_size=10')) return response(200, page);
    return response(200, wrap(order));
  });
  await session.bootstrap();
  const client = createOrdersClient((path, options) => session.request(path, options));
  assert.equal((await client.list()).data[0].id, 78);
  assert.equal((await client.detail(78)).id, 78);
  const authenticatedCalls = calls.filter(([url]) => url.includes('/customers/me/orders'));
  assert.equal(authenticatedCalls.length, 2);
  for (const [, options] of authenticatedCalls) {
    assert.equal(options.headers.Authorization, 'Bearer token-stays-in-memory');
    assert.equal(options.credentials, 'include');
    assert.equal(options.cache, 'no-store');
  }
  assert.equal('access_token' in session.snapshot(), false);
});

test('pages replace placeholders with guarded account history/detail and server-proven cancellation', () => {
  const list = source('src/features/orders/orders-panel.tsx');
  const detail = source('src/features/orders/order-detail-panel.tsx');
  const detailPage = source('src/app/(customer)/(protected)/orders/[id]/page.tsx');

  assert.match(list, /client\.list\(page\)/);
  assert.match(list, /Pagination/);
  assert.match(list, /href=\{`\/orders\/\$\{order\.id\}`\}/);
  assert.match(detail, /client\.detail\(orderId\)/);
  assert.match(detail, /client\.tracking\(orderId\)/);
  assert.match(detail, /checkedTrackingForOrder/);
  assert.match(detail, /<ConfirmationDialog/);
  assert.doesNotMatch(detail, /window\.confirm/);
  assert.match(detail, /client\.cancel\(order\.id\)/);
  assert.match(detail, /setOwned\(\{\s*ownerId:\s*user\.id,\s*order:\s*confirmed\s*\}\)/);
  assert.match(detail, /e\.status\s*===\s*403\s*\|\|\s*e\.status\s*===\s*404/);
  assert.match(detail, /owned\?\.ownerId\s*===\s*user\?\.id/);
  assert.match(detailPage, /Number\.isSafeInteger/);
  for (const value of [list, detail]) {
    assert.doesNotMatch(value, /fetch\(|localStorage|seedData|Math\.random/);
  }
});

test('checkout receipt, recent-orders reconciliation and account header navigate to order details', () => {
  const checkout = source('src/features/checkout/checkout-panel.tsx');
  const header = source('src/features/storefront/customer-header.tsx');
  assert.match(checkout, /href=\{`\/orders\/\$\{receipt\.order_id\}`\}/);
  assert.match(checkout, /href=\{`\/orders\/\$\{order\.id\}`\}/);
  assert.match(header, /href:\s*'\/orders'/);
});

test('backend contracts enforce customer ownership, private no-store responses and pending cancellation', () => {
  const endpoints = source('../backend/app/api/orders.py');
  const service = source('../backend/app/services/order_management.py');
  assert.match(endpoints, /prefix="\/customers\/me\/orders"/);
  assert.match(endpoints, /customer_id=principal\.user\.id/);
  assert.match(
    endpoints,
    /service\.get_order\(order_id=order_id, customer_id=principal\.user\.id\)/
  );
  assert.match(endpoints, /@customer_router\.get\("\/{order_id}\/tracking"/);
  assert.match(endpoints, /@customer_router\.post\("\/{order_id}\/cancel"/);
  assert.match(endpoints, /from app\.api\.http import [^\n]*private_response/);
  const handlers = endpoints
    .split(/^@(?:customer_router|admin_router|checkout_router|delivery_router)\./m)
    .slice(1);
  assert.equal(handlers.length, 13);
  for (const handler of handlers) {
    if (handler.includes('def checkout_cod(')) {
      assert.match(handler, /idempotent_write_response\(response, result\.replayed\)/);
    } else {
      assert.match(handler, /private_response\(response\)/);
    }
  }
  const sharedHttp = source('../backend/app/api/http.py');
  assert.match(sharedHttp, /def idempotent_write_response[^\n]*\n    private_response\(response\)/);
  assert.match(sharedHttp, /"Cache-Control"\] = "private, no-store"/);
  assert.match(sharedHttp, /"Pragma"\] = "no-cache"/);
  assert.match(service, /status.*pending|pending.*status/);
});
