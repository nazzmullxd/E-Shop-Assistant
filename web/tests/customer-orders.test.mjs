import { includesCode } from './code.mjs';
import { readStyle } from './styles.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import {
  orderTone,
  paymentTone,
  paymentLabel,
  paymentMethodLabel,
  trackingEvents,
  trackingDisagrees,
  cancellationBlocked,
} from '../src/features/orders/order-presentation.ts';
const read = filename => readFile(new URL(`../${filename}`, import.meta.url), 'utf8');
const order = {
  status: 'pending',
  payment_status: 'unpaid',
  payment_method: 'cod',
  status_history: [
    {
      old_status: 'pending',
      new_status: 'confirmed',
      note: null,
      created_at: '2026-01-02T10:00:00Z',
    },
    { old_status: null, new_status: 'pending', note: 'Placed', created_at: '2026-01-01T10:00:00Z' },
  ],
};
test('maps every supported order and payment status without equating delivery to payment', () => {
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
    assert.ok(orderTone(status));
  }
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
    assert.ok(paymentTone(status));
    assert.notEqual(paymentLabel(status), 'Payment status unavailable');
  }
  assert.equal(orderTone('delivered'), 'success');
  assert.equal(paymentTone('unpaid'), 'warning');
  assert.equal(paymentMethodLabel('COD'), 'Cash on delivery');
  assert.equal(paymentMethodLabel(null), 'Not recorded');
});
test('timeline uses actual recorded events, sorted without mutating input or fabricating stages', () => {
  const snapshot = JSON.stringify(order);
  assert.deepEqual(
    trackingEvents(order, null).map(e => e.status),
    ['pending', 'confirmed']
  );
  assert.equal(JSON.stringify(order), snapshot);
  const live = {
    events: [
      { status: 'failed_delivery', occurred_at: '2026-01-03T10:00:00Z' },
      { status: 'out_for_delivery', occurred_at: '2026-01-02T10:00:00Z' },
    ],
  };
  assert.deepEqual(
    trackingEvents(order, live).map(e => e.status),
    ['out_for_delivery', 'failed_delivery']
  );
  assert.equal(live.events[0].status, 'failed_delivery');
  assert.deepEqual(trackingEvents(order, { events: [] }), []);
});
test('detail and tracking disagreement includes payment changes', () => {
  assert.equal(trackingDisagrees(order, null), false);
  assert.equal(trackingDisagrees(order, { ...order }), false);
  for (const change of [
    { status: 'confirmed' },
    { payment_status: 'paid' },
    { payment_method: null },
  ]) {
    assert.equal(trackingDisagrees(order, { ...order, ...change }), true);
  }
});
test('each independent cancellation blocker prevents another write', () => {
  const base = { pending: false, loading: false, uncertain: false, stale: false, disagrees: false };
  assert.equal(cancellationBlocked(base), false);
  for (const key of Object.keys(base)) {
    assert.equal(cancellationBlocked({ ...base, [key]: true }), true, key);
  }
});
test('order history uses account navigation, server pagination, payment badge and scope-aware refresh', async () => {
  const source = await read('src/features/orders/orders-panel.tsx');
  for (const token of [
    'CustomerAccountLayout',
    'OrderStatusBadge',
    'PaymentStatusBadge',
    'OrderSkeleton',
    'client.list(page)',
    'Pagination',
    'resourceScope(user?.id,page)',
    'enabled:!!user',
    'useResource<OrderPage>',
    'status may be out of date',
    'Details &amp; tracking',
  ]) {
    assert.ok(includesCode(source, token), token);
  }
});
test('detail retains receipt snapshots and never predicts future milestones', async () => {
  const source = await read('src/features/orders/order-components.tsx');
  for (const token of [
    'OrderTimeline',
    'OrderItems',
    'OrderReceipt',
    'OrderDeliveryAddress',
    'order.subtotal_amount',
    'order.discount_amount',
    'order.delivery_fee',
    'order.total_amount',
    'order.paid_amount',
    'order.recipient_name',
    'order.delivery_instructions',
    'order.customer_note',
    'event.occurred_at',
    'event.note',
    'Only recorded events are shown',
  ]) {
    assert.ok(includesCode(source, token), token);
  }
  assert.doesNotMatch(source, /estimated delivery|progress percentage|Math\.random|fetch\(/i);
});
test('cancellation is explicit, pending-only, server-confirmed and reconciled', async () => {
  const source = await read('src/features/orders/order-detail-panel.tsx');
  for (const token of [
    '<ConfirmationDialog',
    'intent="danger"',
    'busy={pending}',
    '!confirmOpen',
    'canRequestCancellation(order)',
    'client.cancel(order.id)',
    'uncertainRef.current=true',
    'uncertainRef.current=false',
    'cancellationBlocked',
    'trackingDisagrees',
    'setOwned({ownerId:user.id,order:confirmed})',
    'owned?.order.id===orderId',
  ]) {
    assert.ok(includesCode(source, token), token);
  }
  assert.doesNotMatch(source, /window\.confirm|localStorage|fetch\(/);
  assert.match(await read('src/app/(customer)/(protected)/orders/[id]/page.tsx'), /key=\{id\}/);
});
test('responsive and loading states share account CSS without new global imports', async () => {
  const css = readStyle('account.css');
  for (const token of [
    '.ss-order-list-card',
    '.ss-order-detail-grid',
    '.ss-order-timeline',
    '.ss-order-skeleton',
    '@media(max-width:680px)',
    '@media(max-width:420px)',
    '@media(prefers-reduced-motion:reduce)',
    'focus-visible',
  ]) {
    assert.ok(includesCode(css, token), token);
  }
  for (const path of [
    'src/app/(customer)/(protected)/orders/loading.tsx',
    'src/app/(customer)/(protected)/orders/[id]/loading.tsx',
  ]) {
    assert.match(await read(path), /OrderSkeleton/);
  }
});
