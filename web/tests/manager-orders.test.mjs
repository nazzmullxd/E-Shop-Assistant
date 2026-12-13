import { includesCode } from './code.mjs';
import { readStyle, assertStyleOrder } from './styles.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import {
  orderStatusTone,
  paymentStatusTone,
  paymentStatusLabel,
  paymentMethodLabel,
} from '../src/features/orders/payment-presentation.ts';
import {
  managerOrdersQuery,
  ORDER_PERMISSIONS,
  nextOrderStatus,
} from '../src/features/orders/order-delivery-client.ts';
const source = file => readFile(resolve(process.cwd(), file), 'utf8');

test('maps all backend order statuses to distinct semantic meaning', () => {
  assert.equal(orderStatusTone('pending'), 'warning');
  for (const status of ['confirmed', 'processing', 'packed', 'out_for_delivery']) {
    assert.equal(orderStatusTone(status), 'info');
  }
  assert.equal(orderStatusTone('delivered'), 'success');
  assert.equal(orderStatusTone('cancelled'), 'neutral');
  assert.equal(orderStatusTone('failed_delivery'), 'danger');
  assert.equal(orderStatusTone('unexpected'), 'neutral');
});
test('payment statuses remain separate from fulfillment statuses', () => {
  assert.equal(paymentStatusTone('unpaid'), 'warning');
  assert.equal(paymentStatusTone('paid'), 'success');
  assert.equal(paymentStatusTone('refund_pending'), 'warning');
  assert.equal(paymentStatusTone('refunded'), 'neutral');
  assert.equal(paymentStatusTone('failed'), 'danger');
  assert.equal(paymentStatusLabel('partially_refunded'), 'Partially refunded');
  assert.equal(paymentStatusLabel('pending_review'), 'Pending review');
  assert.equal(paymentMethodLabel('cod'), 'Cash on delivery');
  assert.equal(paymentMethodLabel(null), 'Not specified');
});
test('order queue uses existing API filters, shared tables, and server pagination', async () => {
  const page = await source('src/features/orders/manager-orders-panel.tsx');
  for (const name of [
    'DataTable',
    'TableFilterBar',
    'TablePager',
    'StatusBadge',
    'TableMessage',
    'pagination.total_items',
    'api.list({page:initialPage,status:initialStatus})',
    'ORDER_PERMISSIONS.read',
  ]) {
    assert.ok(includesCode(page, name), name);
  }
  assert.match(page, /result\.pagination\.has_next/);
  assert.match(page, /order\.customer_id/);
  assert.match(page, /order\.total_amount/);
  assert.match(page, /order\.payment_status/);
  assert.match(page, /href=\{`\/manager\/orders\/\$\{order\.id\}`\}/);
  assert.doesNotMatch(page, /clientSideSearch|mockOrders|Math\.random\(|revenueChart/);
  assert.equal(
    managerOrdersQuery({ page: 3, status: 'pending' }),
    'page=3&page_size=20&status=pending'
  );
});
test('detail presents immutable checkout records and actual backend events', async () => {
  const page = await source('src/features/orders/manager-order-detail.tsx');
  for (const field of [
    'order.items',
    'item.product_name',
    'item.variant_name',
    'item.sku',
    'item.quantity',
    'item.unit_price',
    'item.line_total',
    'order.subtotal_amount',
    'order.discount_amount',
    'order.delivery_fee',
    'order.total_amount',
    'order.paid_amount',
    'order.recipient_name',
    'order.address_line1',
    'order.status_history',
  ]) {
    assert.ok(includesCode(page, field), field);
  }
  assert.match(
    page,
    /sort\(\(a,\s*b\)\s*=>\s*Date\.parse\(a\.created_at\)\s*-\s*Date\.parse\(b\.created_at\)\)/
  );
  assert.doesNotMatch(
    page,
    /discount_amount\s*[-+*/]|delivery_fee\s*[-+*/]|total_amount\s*[-+*/]|mockOrder|fakeHistory/
  );
});
test('fulfillment and cancellation have permission gates and explicit confirmation dialog', async () => {
  const page = await source('src/features/orders/manager-order-detail.tsx');
  for (const marker of [
    'canFulfill',
    'canCancel',
    "order.status!=='pending'",
    'nextOrderStatus',
    'FocusedDialog',
    'submitAction',
    'cod_cash_collected',
    'cash',
    'cancelReason',
    'minLength={3}',
    'maxLength={500}',
    "action==='cancel'",
    'ORDER_PERMISSIONS.fulfill',
    'ORDER_PERMISSIONS.cancel',
  ]) {
    assert.ok(includesCode(page, marker), marker);
  }
  assert.equal(nextOrderStatus('processing'), 'packed');
  assert.equal(nextOrderStatus('delivered'), null);
  assert.equal(ORDER_PERMISSIONS.cancel, 'orders.cancel');
});
test('locks uncertain mutations until the authoritative detail refresh succeeds', async () => {
  const page = await source('src/features/orders/manager-order-detail.tsx');
  assert.match(page, /setUnconfirmed\(true\)/);
  assert.match(
    page,
    /const verified\s*=\s*await load\(\);\s*if\s*\(verified\)\s*setUnconfirmed\(false\)/
  );
  assert.doesNotMatch(
    page,
    /setUnconfirmed\(false\);setActionError\(''\);setSuccess\(''\);await load/
  );
  assert.match(
    page,
    /if\s*\(inFlight\.current\s*\|\|\s*busy\s*\|\|\s*loading\s*\|\|\s*unconfirmed/
  );
  assert.match(page, /if\s*\(inFlight\.current\s*\|\|\s*loading\)\s*return/);
});
test('styling is scoped, responsive and loaded after inventory', async () => {
  const css = readStyle('manager-workspace.css');
  assertStyleOrder('manager-workspace.css', 'manager-workspace.css');
  for (const selector of [
    '.ss-orders-list',
    '.ss-order-detail',
    '.ss-order-timeline',
    '.ss-order-confirm-cash',
    '@media(max-width:700px)',
    'focus-visible',
    'prefers-reduced-motion',
  ]) {
    assert.ok(includesCode(css, selector), selector);
  }
  assert.doesNotMatch(css, /https:\/\/|@import/);
});

import { orderTone } from '../src/features/orders/order-presentation.ts';
test('manager and customer share the authoritative order status tone', () => {
  assert.equal(orderStatusTone, orderTone);
  for (const status of [
    'pending',
    'confirmed',
    'processing',
    'packed',
    'out_for_delivery',
    'delivered',
    'cancelled',
    'failed_delivery',
  ]) {
    assert.equal(orderStatusTone(status), orderTone(status));
  }
  assert.equal(paymentStatusTone('partially_refunded'), 'warning');
});
