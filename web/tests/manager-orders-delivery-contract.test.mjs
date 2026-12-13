import { includesCode } from './code.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';
import { createManagerSession } from '../src/features/auth/manager-session.ts';
import {
  ManagerOrderError,
  ORDER_PERMISSIONS,
  ORDER_STATUSES,
  managerOrderId,
  managerPage,
  managerOrdersQuery,
  checkedManagerOrderPage,
  checkedManagerOrderDetail,
  checkedDeliveryQueue,
  checkedZones,
  zoneMoney,
  nextOrderStatus,
  orderStatusPayload,
  cancelOrderPayload,
  zonePricingPayload,
  createManagerOrdersClient,
  createDeliveryClient,
} from '../src/features/orders/order-delivery-client.ts';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const user = { id: 2, full_name: 'Staff Tester', role: 'manager' };
const rights = ['catalog.products.read', ...Object.values(ORDER_PERMISSIONS)];
const pag = {
  page: 1,
  page_size: 20,
  total_items: 1,
  total_pages: 1,
  has_next: false,
  has_previous: false,
};
const orderItem = {
  id: 55,
  product_name: 'Rice',
  variant_name: 'Medium',
  sku: 'R-01',
  unit_code: 'kg',
  package_content: null,
  quantity: '2.000',
  unit_price: '110.00',
  line_total: '220.00',
};
const summary = {
  id: 21,
  order_number: 'ORD-2026-00021',
  customer_id: 42,
  status: 'pending',
  payment_method: 'cod',
  payment_status: 'unpaid',
  paid_amount: '0.00',
  subtotal_amount: '220.00',
  discount_amount: '0.00',
  delivery_fee: '40.00',
  total_amount: '260.00',
  currency: 'BDT',
  created_at: '2026-11-20T10:20:30+00:00',
  updated_at: '2026-11-20T10:21:30+00:00',
  items: [orderItem],
};
const detail = {
  ...summary,
  address_id: 11,
  delivery_zone_id: 5,
  recipient_name: 'Buyer',
  recipient_phone: '01710000000',
  address_line1: 'Road 1',
  address_line2: null,
  area: 'Gulshan',
  city: 'Dhaka',
  postal_code: null,
  delivery_instructions: null,
  customer_note: null,
  cancelled_at: null,
  status_history: [
    { old_status: null, new_status: 'pending', note: null, created_at: summary.created_at },
  ],
};
const zone = {
  id: 5,
  name: 'Dhaka North',
  code: 'DHK-N',
  description: null,
  delivery_fee: '40.00',
  free_delivery_threshold: '800.00',
  minimum_order_amount: '200.00',
  is_active: true,
  active_coverage_count: 2,
};
const queueItem = {
  id: 21,
  order_number: summary.order_number,
  status: 'packed',
  recipient_name: 'Buyer',
  recipient_phone: '01710000000',
  address_line1: 'Road 1',
  area: 'Gulshan',
  city: 'Dhaka',
  postal_code: null,
  delivery_fee: '40.00',
  total_amount: '260.00',
  currency: 'BDT',
  created_at: summary.created_at,
  updated_at: summary.updated_at,
};
const respond = (payload, status = 200) =>
  new Response(JSON.stringify(payload), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
function backend({
  permissions = rights,
  failPath = '',
  failCode = 409,
  network = false,
  malformed = false,
} = {}) {
  const calls = [];
  async function fetchImpl(url, opts) {
    calls.push({ url, opts });
    if (url.endsWith('/auth/staff/login') || url.endsWith('/auth/refresh')) {
      return respond({ data: { user, access_token: 'session-token' } });
    }
    if (url.endsWith('/auth/me')) return respond({ data: user });
    if (url.endsWith('/auth/permissions')) {
      return respond({ data: { role: user.role, permissions } });
    }
    if (url === failPath) {
      if (network) throw new Error('Lost connection');
      return respond(
        { error: { message: 'Backend refused operation', code: 'BUSINESS_CONFLICT' } },
        failCode
      );
    }
    if (url.includes('/admin/orders?page=')) return respond({ data: [summary], pagination: pag });
    if (url.endsWith('/admin/orders/21')) return respond({ data: detail });
    if (url.endsWith('/admin/orders/21/status')) {
      return respond({ data: { ...detail, status: 'confirmed' } });
    }
    if (url.endsWith('/admin/orders/21/cancel')) {
      return respond({ data: { ...detail, status: 'cancelled' } });
    }
    if (url.includes('/admin/delivery/orders?page=')) {
      return respond({
        data: malformed ? [{ ...queueItem, delivery_fee: 40.0 }] : [queueItem],
        pagination: pag,
      });
    }
    if (url.endsWith('/admin/delivery/zones')) return respond({ data: [zone] });
    if (url.endsWith('/admin/delivery/zones/5')) {
      return respond({ data: { ...zone, delivery_fee: '60.00' } });
    }
    if (url.endsWith('/admin/delivery/orders/21/status')) {
      return respond({ data: { ...detail, status: 'out_for_delivery' } });
    }
    throw new Error('Unexpected mock URL: ' + url);
  }
  return { calls, fetchImpl };
}
async function connected(opts = {}) {
  const mock = backend(opts);
  const session = createManagerSession(mock.fetchImpl);
  await session.login('staff', 'test password');
  return {
    ...mock,
    session,
    orders: createManagerOrdersClient(session, () => session.snapshot().permissions),
    delivery: createDeliveryClient(session, () => session.snapshot().permissions),
  };
}
test('order IDs and paging are strictly bounded, without unsafe path interpolation', () => {
  assert.equal(managerOrderId(21), 21);
  assert.equal(managerPage(3), 3);
  for (const raw of ['1', '../21', 0, 1.5, -1, Infinity, Number.MAX_SAFE_INTEGER + 1, null]) {
    assert.throws(() => managerOrderId(raw), ManagerOrderError);
  }
  for (const raw of [0, 1000001, -1, '2']) assert.throws(() => managerPage(raw), ManagerOrderError);
  assert.equal(
    managerOrdersQuery({ page: 2, status: 'packed' }),
    'page=2&page_size=20&status=packed'
  );
  assert.equal(managerOrdersQuery({ page: 1, status: '' }), 'page=1&page_size=20');
});
test('order status filters include every backend Literal, reject unsupported values', () => {
  assert.deepEqual(ORDER_STATUSES, [
    'pending',
    'confirmed',
    'processing',
    'packed',
    'out_for_delivery',
    'delivered',
    'cancelled',
    'failed_delivery',
  ]);
  for (const bad of ['draft', '../../login', 'PENDING', '']) {
    if (bad !== '') assert.throws(() => managerOrdersQuery({ status: bad }), ManagerOrderError);
  }
});
test('fulfillment transitions exactly match FastAPI next status and terminal states', () => {
  const statuses = ['pending', 'confirmed', 'processing', 'packed', 'out_for_delivery'];
  const next = ['confirmed', 'processing', 'packed', 'out_for_delivery', 'delivered'];
  statuses.forEach((s, i) => assert.equal(nextOrderStatus(s), next[i]));
  for (const terminal of ['delivered', 'cancelled', 'failed_delivery', 'nonsense']) {
    assert.equal(nextOrderStatus(terminal), null);
  }
});
test('COD cash collection cannot be submitted without explicit delivered confirmation', () => {
  assert.deepEqual(
    orderStatusPayload('delivered', { cod_cash_collected: true, note: ' Cash received ' }),
    { status: 'delivered', note: 'Cash received', cod_cash_collected: true }
  );
  for (const [status, opts] of [
    ['delivered', {}],
    ['confirmed', { cod_cash_collected: true }],
    ['failed_delivery', {}],
    ['delivered', { cod_cash_collected: 'true' }],
    ['packed', { note: 'x'.repeat(501) }],
    ['packed', { note: { bad: true } }],
  ]) {
    assert.throws(() => orderStatusPayload(status, opts), ManagerOrderError);
  }
  assert.deepEqual(orderStatusPayload('packed'), {
    status: 'packed',
    note: null,
    cod_cash_collected: false,
  });
});
test('cancellation requires a meaningful reason and no browser-created metadata', () => {
  assert.deepEqual(cancelOrderPayload(' Staff requested cancellation '), {
    reason: 'Staff requested cancellation',
  });
  for (const reason of ['', 'x', 'x  ', 'z'.repeat(501), false]) {
    assert.throws(() => cancelOrderPayload(reason), ManagerOrderError);
  }
});
test('monetary settings preserve exact decimal strings, explicit null and no unknown fields', () => {
  assert.deepEqual(
    zonePricingPayload({ delivery_fee: '42.50', free_delivery_threshold: null, is_active: false }),
    { delivery_fee: '42.50', free_delivery_threshold: null, is_active: false }
  );
  assert.equal(zoneMoney(' 0.99 '), '0.99');
  for (const value of [
    1.99,
    true,
    '-1.00',
    '1e2',
    '1.234',
    '',
    '9999999999999.00',
    '999999999999.99',
    null,
  ]) {
    assert.throws(() => zoneMoney(value), ManagerOrderError);
  }
  for (const v of [
    {},
    { is_active: null },
    { minimum_order_amount: null },
    { address: 'example' },
    { delivery_fee: 12.3 },
  ]) {
    assert.throws(() => zonePricingPayload(v), ManagerOrderError);
  }
});
test('order list/detail, zone and queue reject mismatched and malformed backend data', () => {
  assert.equal(
    checkedManagerOrderPage({ data: [summary], pagination: pag }).data[0].customer_id,
    42
  );
  assert.equal(checkedManagerOrderDetail({ data: detail }).delivery_fee, '40.00');
  assert.equal(checkedDeliveryQueue({ data: [queueItem], pagination: pag }).data[0].id, 21);
  assert.equal(checkedZones({ data: [zone] })[0].id, 5);
  assert.throws(() =>
    checkedManagerOrderPage({ data: [{ ...summary, customer_id: undefined }], pagination: pag })
  );
  assert.throws(() => checkedManagerOrderDetail({ data: { ...detail, paid_amount: 300 } }));
  assert.throws(() =>
    checkedDeliveryQueue({ data: [{ ...queueItem, total_amount: 260 }], pagination: pag })
  );
  assert.throws(() =>
    checkedDeliveryQueue({ data: [{ ...queueItem, status: 'pending' }], pagination: pag })
  );
  assert.throws(() => checkedZones({ data: [{ ...zone, delivery_fee: 40 }] }));
  assert.throws(() => checkedZones({ data: [zone, zone] }));
});
test('customer order and manager data uses the authenticated same-origin manager transport', async () => {
  const { orders, delivery, calls } = await connected();
  assert.equal(
    (await orders.list({ page: 1, status: 'pending' })).data[0].order_number,
    summary.order_number
  );
  assert.equal((await orders.detail(21)).id, 21);
  assert.equal((await delivery.queue(1)).data[0].id, 21);
  assert.equal((await delivery.zones())[0].id, 5);
  for (const c of calls.filter(c => c.url.includes('/admin/'))) {
    assert.equal(c.opts.headers.Authorization, 'Bearer session-token');
    assert.equal(c.opts.credentials, 'include');
    assert.equal(c.opts.cache, 'no-store');
  }
});
test('exact manager fulfillment/cancel and delivery desk write methods, paths and minimal payloads', async () => {
  const { orders, delivery, calls } = await connected();
  assert.equal(
    (await orders.transition(21, 'pending', 'confirmed', { note: ' Stock holds verified ' }))
      .status,
    'confirmed'
  );
  assert.equal((await orders.cancel(21, 'Customer unavailable')).status, 'cancelled');
  assert.equal(
    (await delivery.transition(21, 'packed', 'out_for_delivery')).status,
    'out_for_delivery'
  );
  assert.equal((await delivery.updateZone(5, { delivery_fee: '60.00' })).delivery_fee, '60.00');
  const writes = calls.filter(
    c => c.url.includes('/admin/') && ['PATCH', 'POST'].includes(c.opts.method)
  );
  assert.deepEqual(
    writes.map(c => [c.url, c.opts.method]),
    [
      ['/api/v1/admin/orders/21/status', 'PATCH'],
      ['/api/v1/admin/orders/21/cancel', 'POST'],
      ['/api/v1/admin/delivery/orders/21/status', 'PATCH'],
      ['/api/v1/admin/delivery/zones/5', 'PATCH'],
    ]
  );
  assert.deepEqual(JSON.parse(writes[0].opts.body), {
    status: 'confirmed',
    note: 'Stock holds verified',
    cod_cash_collected: false,
  });
  assert.deepEqual(JSON.parse(writes[1].opts.body), { reason: 'Customer unavailable' });
  assert.deepEqual(JSON.parse(writes[2].opts.body), {
    status: 'out_for_delivery',
    note: null,
    cod_cash_collected: false,
  });
  assert.deepEqual(JSON.parse(writes[3].opts.body), { delivery_fee: '60.00' });
  assert.ok(
    writes.every(c => !('Idempotency-Key' in c.opts.headers)),
    'Backend does not advertise idempotency header for these endpoints'
  );
});
test('frontend refuses skipped order transitions, invalid delivery transitions and missing COD confirmation before HTTP', async () => {
  const { orders, delivery, calls } = await connected();
  const before = calls.length;
  await assert.rejects(
    orders.transition(21, 'pending', 'delivered', { cod_cash_collected: true }),
    ManagerOrderError
  );
  await assert.rejects(delivery.transition(21, 'pending', 'out_for_delivery'), ManagerOrderError);
  await assert.rejects(delivery.transition(21, 'out_for_delivery', 'delivered'), ManagerOrderError);
  await assert.rejects(orders.cancel(21, ''), ManagerOrderError);
  assert.equal(calls.length, before);
});
test('manager read-only and delivery-only rights are enforced before API writes', async () => {
  const { orders, delivery, calls } = await connected({
    permissions: ['catalog.products.read', ORDER_PERMISSIONS.read],
  });
  await orders.list();
  await orders.detail(21);
  for (const method of [
    () => orders.cancel(21, 'Not available'),
    () => orders.transition(21, 'pending', 'confirmed'),
    () => delivery.queue(),
    () => delivery.zones(),
    () => delivery.updateZone(5, { delivery_fee: '99.00' }),
  ]) {
    await assert.rejects(method(), ManagerOrderError);
  }
  assert.equal(calls.filter(c => c.url.includes('/admin/') && c.opts.method !== 'GET').length, 0);
});
test('delivery permissions do not implicitly authorize admin order cancellation or general order reads', async () => {
  const { orders, delivery, calls } = await connected({
    permissions: ['catalog.products.read', ORDER_PERMISSIONS.delivery],
  });
  assert.equal((await delivery.queue()).data[0].id, 21);
  await assert.rejects(delivery.transition(21, 'packed', 'out_for_delivery'), ManagerOrderError);
  await assert.rejects(orders.list(), ManagerOrderError);
  await assert.rejects(orders.cancel(21, 'Insufficient rights'), ManagerOrderError);
  assert.equal(calls.filter(c => c.url.includes('/admin/orders')).length, 0);
});
test('backend business conflicts and uncertain network failures remain failures, never success', async () => {
  const path = '/api/v1/admin/orders/21/status';
  const { orders } = await connected({ failPath: path });
  await assert.rejects(orders.transition(21, 'pending', 'confirmed'), e => e.status === 409);
  const { orders: other } = await connected({ failPath: path, network: true });
  await assert.rejects(
    other.transition(21, 'pending', 'confirmed'),
    e => e.code === 'NETWORK_ERROR'
  );
});
test('rejects wrong order/zone identity, malformed queue, and post-confirmation data mismatch', async () => {
  const fetchImpl = async url => {
    if (url.endsWith('/auth/staff/login') || url.endsWith('/auth/refresh')) {
      return respond({ data: { user, access_token: 'session-token' } });
    }
    if (url.endsWith('/auth/me')) return respond({ data: user });
    if (url.endsWith('/auth/permissions')) {
      return respond({ data: { role: user.role, permissions: rights } });
    }
    if (url.endsWith('/admin/orders/21')) return respond({ data: { ...detail, id: 999 } });
    if (url.endsWith('/admin/delivery/zones/5')) return respond({ data: { ...zone, id: 999 } });
    return respond({ data: [] });
  };
  const session = createManagerSession(fetchImpl);
  await session.login('staff', 'secret');
  await assert.rejects(
    createManagerOrdersClient(session, () => session.snapshot().permissions).detail(21),
    ManagerOrderError
  );
  await assert.rejects(
    createDeliveryClient(session, () => session.snapshot().permissions).updateZone(5, {
      delivery_fee: '50.00',
    }),
    ManagerOrderError
  );
  const { delivery } = await connected({ malformed: true });
  await assert.rejects(delivery.queue(), ManagerOrderError);
});
test('route components integrate screens and render current screens', () => {
  const pages = [
    'src/app/manager/(workspace)/orders/page.tsx',
    'src/app/manager/(workspace)/orders/[id]/page.tsx',
    'src/app/manager/(workspace)/delivery/page.tsx',
  ];
  for (const relative of pages) {
    const data = readFileSync(resolve(root, relative), 'utf8');
    assert.ok(!includesCode(data, '<MigrationPage'), relative);
  }
  const detail = readFileSync(
    resolve(root, 'src/features/orders/manager-order-detail.tsx'),
    'utf8'
  );
  const delivery = readFileSync(
    resolve(root, 'src/features/orders/manager-delivery-panel.tsx'),
    'utf8'
  );
  assert.match(detail, /status_history/);
  assert.match(detail, /cod_cash_collected/);
  assert.match(detail, /unconfirmed/);
  assert.match(delivery, /uncertain/);
  assert.match(delivery, /rechecking\s*&&\s*queue/);
  assert.match(delivery, /free_delivery_threshold/);
  assert.match(delivery, /cashConfirmed/);
  assert.ok(!includesCode(detail, 'localStorage') && !includesCode(delivery, 'localStorage'));
});
