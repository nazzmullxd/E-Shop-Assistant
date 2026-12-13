import { includesCode } from './code.mjs';
import { readStyle } from './styles.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { resolve, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createManagerSession } from '../src/features/auth/manager-session.ts';
import {
  INVENTORY_PERMISSIONS,
  InventoryError,
  inventoryId,
  stockDecimal,
  receiptPayload,
  adjustmentPayload,
  batchStatusPayload,
  inventoryQuery,
  createInventoryClient,
  freshInventoryKey,
  newStockAttempt,
  readPendingStock,
  writePendingStock,
  clearPendingStock,
} from '../src/features/inventory/inventory-client.ts';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const source = p => readFile(join(root, p), 'utf8');
const staff = { id: 17, role: 'manager', full_name: 'Test manager' };
const rights = ['catalog.products.read', ...Object.values(INVENTORY_PERMISSIONS)];
const receipt = {
  quantity: '4.125',
  batch_code: ' lot-01 ',
  expiry_date: '2027-01-10',
  supplier_reference: ' supplier A ',
  status: 'available',
};
const adjustment = {
  movement_type: 'adjustment_out',
  quantity: '2.500',
  reason: ' Damaged carton ',
};
const stat = { status: 'quarantined', reason: ' Inspection needed ' };
const pagination = {
  page: 1,
  page_size: 20,
  total_items: 1,
  total_pages: 1,
  has_next: false,
  has_previous: false,
};
const batch = {
  received_at: '2026-11-20T10:00:00Z',
  created_at: '2026-11-20T10:00:00Z',
  supplier_reference: null,
  id: 50,
  variant_id: 7,
  batch_code: 'LOT-01',
  received_quantity: '10.000',
  remaining_quantity: '7.500',
  expiry_date: '2027-01-10',
  status: 'available',
};
const movement = {
  created_at: '2026-11-20T10:00:00Z',
  reason: null,
  order_id: null,
  actor_user_id: null,
  id: 90,
  batch_id: 50,
  variant_id: 7,
  quantity_delta: '4.125',
  quantity_after: '7.500',
  movement_type: 'receipt',
};
const respond = (body, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
function backend({
  permissions = rights,
  failAt = null,
  failStatus = 409,
  failNetwork = false,
} = {}) {
  const calls = [];
  let failurePending = true;
  const fetchImpl = async (url, opts) => {
    calls.push({ url, opts });
    if (url === '/api/v1/auth/staff/login' || url === '/api/v1/auth/refresh') {
      return respond({ data: { user: staff, access_token: 'test-token' } });
    }
    if (url === '/api/v1/auth/me') return respond({ data: staff });
    if (url === '/api/v1/auth/permissions') {
      return respond({ data: { role: 'manager', permissions } });
    }
    if (url === failAt && failurePending) {
      failurePending = false;
      if (failNetwork) throw new Error('Transport disconnected');
      return respond(
        { error: { code: 'BUSINESS_CONFLICT', message: 'Backend stock operation rejected.' } },
        failStatus
      );
    }
    if (url.includes('/availability')) {
      return respond({
        data: {
          variant_id: 7,
          available_quantity: '7.500',
          quarantined_quantity: '0.000',
          expired_unreconciled_quantity: '0.000',
          next_expiry_date: '2027-01-10',
        },
      });
    }
    if (url.includes('/batches/50/adjustments')) {
      return respond(
        {
          data: {
            batch,
            movement: { ...movement, movement_type: 'adjustment_out' },
            replayed: false,
          },
        },
        201
      );
    }
    if (url.includes('/batches/50/status')) {
      return respond({ data: { batch: { ...batch, status: 'quarantined' }, changed: true } });
    }
    if (url.endsWith('/batches/50')) return respond({ data: batch });
    if (url.endsWith('/batches') && opts.method === 'POST') {
      return respond({ data: { batch, movement, replayed: false } }, 201);
    }
    if (url.includes('/batches?')) return respond({ data: [batch], pagination });
    if (url.includes('/movements?')) return respond({ data: [movement], pagination });
    if (url.includes('/alerts?')) {
      return respond({
        data: [
          {
            kind: 'low_stock',
            variant_id: 7,
            batch_id: null,
            quantity: '7.500',
            expiry_date: null,
            reorder_level: '10.000',
          },
        ],
        pagination,
      });
    }
    if (url.includes('/reconciliation?')) {
      return respond({
        data: [
          {
            batch_id: 50,
            variant_id: 7,
            status: 'available',
            expiry_date: null,
            remaining_quantity: '7.500',
            last_quantity_after: '7.500',
            reserved_quantity: '0.000',
            stale_reserved_quantity: '0.000',
            issues: [],
          },
        ],
        pagination,
      });
    }
    throw new Error(`Unexpected URL ${url}`);
  };
  return { fetchImpl, calls };
}
async function connected(options = {}) {
  const mock = backend(options);
  const session = createManagerSession(mock.fetchImpl);
  await session.login('staff', 'secret');
  return {
    ...mock,
    session,
    client: createInventoryClient(session, () => session.snapshot().permissions),
  };
}
function storage() {
  const map = new Map();
  return {
    getItem: key => map.get(key) ?? null,
    setItem: (key, val) => map.set(key, val),
    removeItem: key => map.delete(key),
    map,
  };
}

test('inventory IDs and decimal strings reject floats, scientific notation, excess scale, negative and invalid IDs', () => {
  for (const bad of [
    0,
    -1,
    '0',
    '1e3',
    '../auth',
    '1/3',
    '01',
    null,
    1.5,
    Number.MAX_SAFE_INTEGER + 1,
  ]) {
    assert.throws(() => inventoryId(bad), InventoryError);
  }
  assert.equal(inventoryId('13'), 13);
  assert.equal(stockDecimal('1.250'), '1.250');
  for (const bad of [
    -1,
    '-1',
    '0.000',
    '1e2',
    '1.0000',
    '0.1009',
    '999999999999.99',
    '',
    'abc',
    true,
  ]) {
    assert.throws(() => stockDecimal(bad), InventoryError, String(bad));
  }
  assert.equal(stockDecimal('0', { positive: false }), '0');
});
test('receipt/adjustment/status canonical payloads match FastAPI schema and constraints', () => {
  assert.deepEqual(receiptPayload(receipt), {
    quantity: '4.125',
    batch_code: 'LOT-01',
    expiry_date: '2027-01-10',
    supplier_reference: 'supplier A',
    status: 'available',
  });
  assert.deepEqual(adjustmentPayload(adjustment), {
    movement_type: 'adjustment_out',
    quantity: '2.500',
    reason: 'Damaged carton',
  });
  assert.deepEqual(batchStatusPayload(stat), {
    status: 'quarantined',
    reason: 'Inspection needed',
  });
  for (const r of [
    { batch_code: 'not allowed!' },
    { expiry_date: '2027-02-29' },
    { status: 'expired' },
    { supplier_reference: 'a'.repeat(151) },
    { quantity: '0' },
  ]) {
    assert.throws(() => receiptPayload({ ...receipt, ...r }), InventoryError);
  }
  for (const a of [
    { movement_type: 'sale' },
    { reason: 'x' },
    { quantity: '-3' },
    { quantity: '1.1234' },
  ]) {
    assert.throws(() => adjustmentPayload({ ...adjustment, ...a }), InventoryError);
  }
  assert.throws(() => batchStatusPayload({ ...stat, status: 'other' }), InventoryError);
  assert.throws(() => batchStatusPayload({ ...stat, reason: 'x' }), InventoryError);
});
test('report filter queries permit documented fields only and guard invalid dates, ranges and enum values', () => {
  assert.equal(
    inventoryQuery({ page: 2, status: 'available', expiring_before: '2027-01-31' }, 'batches'),
    'page=2&per_page=20&status=available&expiring_before=2027-01-31'
  );
  assert.equal(
    inventoryQuery({ variant_id: 7, kind: 'expiring', days_ahead: 0 }, 'alerts'),
    'page=1&per_page=20&days_ahead=0&kind=expiring&variant_id=7'
  );
  assert.equal(
    inventoryQuery(
      {
        page: 4,
        batch_id: 50,
        from_date: '2027-01-10',
        to_date: '2027-01-31',
        movement_type: 'receipt',
      },
      'movements'
    ),
    'page=4&per_page=20&movement_type=receipt&from_date=2027-01-10&to_date=2027-01-31&batch_id=50'
  );
  for (const [filters, kind] of [
    [{ status: 'draft' }, 'batches'],
    [{ days_ahead: 366 }, 'alerts'],
    [{ kind: 'random' }, 'alerts'],
    [{ per_page: 101 }, 'movements'],
    [{ variant_id: '../etc' }, 'movements'],
    [{ from_date: '2027-02-29' }, 'movements'],
    [{ from_date: '2027-02-04', to_date: '2027-02-01' }, 'movements'],
  ]) {
    assert.throws(() => inventoryQuery(filters, kind), InventoryError);
  }
  assert.ok(
    !inventoryQuery({ limit: 10000, stock_after: '999' }, 'alerts').includes('stock_after')
  );
});
test('all inventory report routes use session bearer, private no-store, and response envelopes', async () => {
  const { client, calls } = await connected();
  assert.equal((await client.availability(7)).available_quantity, '7.500');
  assert.equal((await client.batches(7, { page: 1 })).data[0].id, 50);
  assert.equal((await client.batch(50)).status, 'available');
  assert.equal((await client.alerts({ kind: 'low_stock' })).data[0].kind, 'low_stock');
  assert.equal((await client.movements({ variant_id: 7 })).data[0].quantity_delta, '4.125');
  assert.deepEqual((await client.reconciliation({ variant_id: 7 })).data[0].issues, []);
  const paths = calls.filter(c => c.url.includes('/admin/inventory')).map(c => c.url);
  assert.ok(paths.some(x => x.includes('/variants/7/availability')));
  assert.ok(paths.some(x => x.includes('/variants/7/batches?')));
  assert.ok(paths.some(x => x.endsWith('/batches/50')));
  assert.ok(
    paths.some(x => x.includes('/alerts?')) &&
      paths.some(x => x.includes('/movements?')) &&
      paths.some(x => x.includes('/reconciliation?'))
  );
  assert.ok(
    calls
      .filter(c => c.url.includes('/admin/inventory'))
      .every(
        c =>
          c.opts.headers.Authorization === 'Bearer test-token' &&
          c.opts.cache === 'no-store' &&
          c.opts.credentials === 'include'
      )
  );
});
test('stock receipt and adjustment send one valid Idempotency-Key, exact decimal payload and no client balances', async () => {
  const { client, calls } = await connected();
  const key = 'stock-12345678';
  assert.equal((await client.receive(7, receipt, key)).batch.id, 50);
  assert.equal((await client.adjust(50, adjustment, key)).movement.movement_type, 'adjustment_out');
  const writes = calls.filter(c => c.url.includes('/admin/inventory') && c.opts.method === 'POST');
  assert.deepEqual(
    writes.map(c => c.url),
    ['/api/v1/admin/inventory/variants/7/batches', '/api/v1/admin/inventory/batches/50/adjustments']
  );
  for (const write of writes) {
    assert.equal(write.opts.headers['Idempotency-Key'], key);
    assert.equal(write.opts.headers.Authorization, 'Bearer test-token');
    assert.ok(!('remaining_quantity' in JSON.parse(write.opts.body)));
  }
  assert.equal(JSON.parse(writes[0].opts.body).quantity, '4.125');
  assert.equal(JSON.parse(writes[1].opts.body).quantity, '2.500');
});
test('status transitions send only the backend-recognized PATCH; never add invented idempotency key', async () => {
  const { client, calls } = await connected();
  assert.equal((await client.setStatus(50, stat)).changed, true);
  const request = calls.find(c => c.url.endsWith('/batches/50/status'));
  assert.equal(request.opts.method, 'PATCH');
  assert.deepEqual(JSON.parse(request.opts.body), {
    status: 'quarantined',
    reason: 'Inspection needed',
  });
  assert.equal(request.opts.headers['Idempotency-Key'], undefined);
});
test('read-only / partial staff permissions prevent privileged operations before HTTP', async () => {
  const { client, calls } = await connected({
    permissions: ['catalog.products.read', INVENTORY_PERMISSIONS.read],
  });
  await client.availability(7);
  await client.alerts();
  await client.batches(7);
  await assert.rejects(client.receive(7, receipt, 'stock-12345678'), InventoryError);
  await assert.rejects(client.adjust(50, adjustment, 'stock-12345678'), InventoryError);
  await assert.rejects(client.setStatus(50, stat), InventoryError);
  await assert.rejects(client.reconciliation(), InventoryError);
  await assert.rejects(client.movements(), InventoryError);
  assert.equal(
    calls.filter(c => c.url.includes('/admin/inventory') && c.opts.method !== 'GET').length,
    0
  );
});
test('backend business conflict and network errors never become successful stock writes', async () => {
  const path = '/api/v1/admin/inventory/variants/7/batches';
  const { client } = await connected({ failAt: path });
  await assert.rejects(client.receive(7, receipt, 'stock-12345678'), x => x.status === 409);
  const { client: network } = await connected({ failAt: path, failNetwork: true });
  await assert.rejects(
    network.receive(7, receipt, 'stock-12345678'),
    x => x.code === 'NETWORK_ERROR'
  );
});
test('auth transport rejects unsafe extra headers and invalid key shapes', async () => {
  const { session, calls } = await connected();
  for (const extra of [
    { 'Idempotency-Key': 'a' },
    { Authorization: 'Bearer rogue' },
    { 'Idempotency-Key': 'stock-12345678', Authorization: 'x' },
  ]) {
    await assert.rejects(session.request('/admin/inventory/alerts', { headers: extra }), TypeError);
  }
  assert.equal(calls.filter(x => x.url.includes('/admin/inventory')).length, 0);
  const fake = createInventoryClient(session, () => rights);
  await assert.rejects(fake.receive(7, receipt, 'bad'), InventoryError);
});
test('pending inventory attempts keep identical entity, payload and key through tab reload; no auth tokens', () => {
  const store = storage();
  const attempt = newStockAttempt('receipt', staff.id, 7, receipt, 'stock-12345678');
  writePendingStock(store, attempt);
  assert.deepEqual(readPendingStock(store, staff.id), attempt);
  assert.equal(readPendingStock(store, 77), null);
  assert.equal(store.map.size, 1);
  assert.ok(!JSON.stringify([...store.map.values()]).includes('access_token'));
  assert.throws(
    () =>
      writePendingStock(store, { ...attempt, payload: { ...attempt.payload, quantity: '3.0000' } }),
    InventoryError
  );
  assert.deepEqual(readPendingStock(store, staff.id), attempt);
  clearPendingStock(store, staff.id);
  assert.equal(readPendingStock(store, staff.id), null);
});
test('corrupt or unavailable pending storage fails closed, secure random keys required', () => {
  const store = storage();
  store.setItem('smartstock:n12:inventory:17', 'not valid json');
  assert.deepEqual(readPendingStock(store, 17), { corrupt: true });
  assert.deepEqual(readPendingStock(null, 17), { corrupt: true });
  assert.throws(
    () =>
      writePendingStock(null, newStockAttempt('adjustment', 17, 50, adjustment, 'stock-12345678')),
    InventoryError
  );
  assert.throws(() => freshInventoryKey({}), InventoryError);
  assert.match(
    freshInventoryKey({ randomUUID: () => '00000000-0000-4000-a000-123456789abc' }),
    /^stock-/
  );
});
test('API malformed report payload rejected without fallback fake stock', async () => {
  const client = createInventoryClient(
    { request: async () => ({ data: [], pagination: { page: 'x' } }) },
    () => rights
  );
  await assert.rejects(client.batches(7), InventoryError);
  const client2 = createInventoryClient({ request: async () => ({ data: null }) }, () => rights);
  await assert.rejects(client2.availability(7), InventoryError);
});
test('Next inventory route, scope, status reconciliation, stock pending handling and no raw HTML', async () => {
  const page = await source('src/app/manager/(workspace)/inventory/page.tsx');
  const panel = await source('src/features/inventory/inventory-panel.tsx');
  const session = await source('src/features/auth/session-transport.ts');
  const css = readStyle('manager-workspace.css');
  const variantPage = await source('src/features/catalog/product-variants.tsx');
  assert.match(page, /<InventoryPanel /);
  for (const marker of [
    'availability',
    'batches',
    'alerts',
    'movements',
    'reconciliation',
    'submitStock',
    'sendAttempt',
    'stockPending',
    'pendingReady',
    'writePendingStock',
    'readPendingStock',
    'clearPendingStock',
    'verifyStatus',
    'statusUncertain',
    'window.confirm',
  ]) {
    assert.ok(includesCode(panel, marker), `Missing ${marker}`);
  }
  assert.match(css, /\.ss-inventory/);
  assert.match(css, /\.ss-inv-tabs/);
  assert.match(panel, /className="ss-inventory/);
  assert.match(variantPage, /manager\/inventory\?variant_id=/);
  assert.match(session, /Idempotency-Key/);
  assert.doesNotMatch(panel, /dangerouslySetInnerHTML|innerHTML|localStorage|\bfetch\(/);
  assert.doesNotMatch(panel, /quantity_after\s*\+|remaining_quantity\s*[+\-*=/]/);
});

test('movement date validation preserves query order, leap days and inclusive date ranges', () => {
  const q = filters => inventoryQuery(filters, 'movements');
  assert.equal(
    q({ from_date: '2028-02-29', to_date: '2028-02-29', variant_id: 7 }),
    'page=1&per_page=20&from_date=2028-02-29&to_date=2028-02-29&variant_id=7'
  );
  assert.equal(q({ to_date: '2028-03-01' }), 'page=1&per_page=20&to_date=2028-03-01');
  assert.throws(
    () => q({ from_date: '2028-03-01', to_date: '2028-02-29' }),
    /From date cannot be after to date/
  );
  assert.throws(
    () => q({ from_date: '2027-02-29', to_date: '2028-03-01' }),
    /Invalid calendar date/
  );
  assert.throws(
    () => q({ from_date: '2028-02-28', to_date: '2028-02-30' }),
    /Invalid calendar date/
  );
});
