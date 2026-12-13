import { readStyle, assertStyleOrder } from './styles.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';
import {
  deliveryQueueSummary,
  deliveryNextStep,
  preparedDeliveryAction,
  deliveryZoneChanges,
  ManagerOrderError,
} from '../src/features/orders/order-delivery-client.ts';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const read = path => readFileSync(resolve(root, path), 'utf8');
const component = read('src/features/orders/manager-delivery-panel.tsx');
const styles = readStyle('manager-workspace.css');
const zone = {
  id: 4,
  name: 'Dhaka Central',
  code: 'DHK-C',
  description: null,
  delivery_fee: '40.00',
  free_delivery_threshold: '900.00',
  minimum_order_amount: '200.00',
  is_active: true,
  active_coverage_count: 2,
};
const editor = { id: 4, fee: '40.00', threshold: '900.00', minimum: '200.00', active: true };
const packed = {
  id: 11,
  order_number: 'ORD-11',
  status: 'packed',
  total_amount: '540.00',
  currency: 'BDT',
};
const transit = { ...packed, id: 12, status: 'out_for_delivery' };

test('exposes only backend-defined delivery transitions', () => {
  assert.equal(deliveryNextStep('packed'), 'out_for_delivery');
  assert.equal(deliveryNextStep('out_for_delivery'), 'delivered');
  for (const status of [
    'pending',
    'delivered',
    'failed_delivery',
    'cancelled',
    'driver_assigned',
  ]) {
    assert.equal(deliveryNextStep(status), null);
  }
  assert.deepEqual(preparedDeliveryAction(packed), {
    current: 'packed',
    target: 'out_for_delivery',
    options: { note: '', cod_cash_collected: false },
  });
});
test('COD collection must be an explicit physical confirmation', () => {
  assert.throws(() => preparedDeliveryAction(transit), ManagerOrderError);
  assert.throws(
    () => preparedDeliveryAction(transit, { confirmedCash: false }),
    /Confirm that the full COD cash/
  );
  assert.deepEqual(
    preparedDeliveryAction(transit, { confirmedCash: true, note: '  Received in full  ' }),
    {
      current: 'out_for_delivery',
      target: 'delivered',
      options: { note: 'Received in full', cod_cash_collected: true },
    }
  );
  assert.throws(
    () => preparedDeliveryAction({ ...packed, status: 'delivered' }, { confirmedCash: true }),
    ManagerOrderError
  );
});
test('rejects invalid or oversized delivery notes', () => {
  assert.throws(() => preparedDeliveryAction(packed, { note: 'a'.repeat(501) }), ManagerOrderError);
  assert.throws(
    () => preparedDeliveryAction(packed, { note: { text: 'not text' } }),
    ManagerOrderError
  );
  assert.throws(() => preparedDeliveryAction({ ...packed, id: -1 }), ManagerOrderError);
});
test('counts cannot masquerade as global queue totals', () => {
  assert.deepEqual(deliveryQueueSummary([packed, transit, packed]), { packed: 2, inTransit: 1 });
  assert.deepEqual(deliveryQueueSummary([]), { packed: 0, inTransit: 0 });
  assert.throws(() => deliveryQueueSummary(null), ManagerOrderError);
  assert.match(component, /on this page/);
  assert.match(component, /queue\.pagination\.total_items/);
});
test('zone editor emits minimal permitted backend patch, including threshold disable', () => {
  assert.equal(deliveryZoneChanges(zone, editor), null);
  assert.deepEqual(
    deliveryZoneChanges(zone, { ...editor, fee: '45.50', threshold: '', active: false }),
    { delivery_fee: '45.50', free_delivery_threshold: null, is_active: false }
  );
  assert.deepEqual(deliveryZoneChanges(zone, { ...editor, minimum: '250.00' }), {
    minimum_order_amount: '250.00',
  });
  assert.throws(() => deliveryZoneChanges(zone, { ...editor, fee: '-1' }), ManagerOrderError);
  assert.throws(() => deliveryZoneChanges(zone, { ...editor, id: 99 }), ManagerOrderError);
  assert.throws(
    () => deliveryZoneChanges(zone, { ...editor, threshold: 'bad-money' }),
    ManagerOrderError
  );
});
test('delivery workflow is permission-aware and retains conservative uncertain-write reconciliation', () => {
  assert.match(component, /canManage\(user,\s*permissions,\s*ORDER_PERMISSIONS\.delivery\)/);
  assert.match(component, /canManage\(user,\s*permissions,\s*ORDER_PERMISSIONS\.fulfill\)/);
  assert.match(
    component,
    /if\s*\(rechecking\s*&&\s*queue\s*&&\s*!queueLoading\s*&&\s*zones\s*&&\s*!zonesLoading\)/
  );
  assert.match(component, /setUncertain\(true\)/);
  assert.match(component, /setQueueReload\(value\s*=>\s*value\s*\+\s*1\)/);
  assert.match(component, /setZonesReload\(value\s*=>\s*value\s*\+\s*1\)/);
  assert.match(
    component,
    /await api\(\)\.transition\(selectedOrder\.id,\s*action\.current,\s*action\.target,\s*action\.options\)/
  );
  assert.match(component, /await api\(\)\.updateZone\(original\.id,\s*changes\)/);
});
test('has two complete views, link to existing order, and dedicated confirmation dialogs', () => {
  assert.match(component, /aria-controls="ss-delivery-queue-view"/);
  assert.match(component, /aria-controls="ss-delivery-zones-view"/);
  assert.match(component, /href=\{`\/manager\/orders\/\$\{item\.id\}`\}/);
  assert.match(component, /DataTable\s+caption="Delivery desk queue"/);
  assert.match(component, /DataTable\s+caption="Configured delivery zones"/);
  assert.match(component, /TablePager\s+label="Delivery queue"/);
  assert.match(component, /FocusedDialog\s+title=\{\s*selectedOrder\.status/);
  assert.match(component, /COD amount to collect/);
  assert.match(component, /cashConfirmed/);
  assert.match(component, /Existing placed orders retain their historical checkout totals/);
  assert.doesNotMatch(component, /navigator\.geolocation|driver_location|route_map|fakeTotal/);
});
test('delivery styles are scoped, responsive and follow order styles', () => {
  assert.match(styles, /\.ss-manager-workspace \.ss-delivery-workspace/);
  assert.match(styles, /\.ss-delivery-surface\[hidden\]\s*\{\s*display:\s*none\s*!important;/);
  assert.match(styles, /@media\s*\(max-width:\s*600px\)/);
  assert.match(styles, /:focus-visible/);
  assert.match(styles, /prefers-reduced-motion/);
  assertStyleOrder('manager-workspace.css', 'manager-workspace.css');
});
test('source preserves backend-derived amounts and disallows new data contracts', () => {
  assert.match(component, /selectedOrder\.total_amount/);
  assert.match(component, /selectedOrder\.currency/);
  assert.match(component, /zoneRecord\.active_coverage_count/);
  assert.match(component, /createDeliveryClient\(session/);
  assert.doesNotMatch(
    component,
    /\bMath\.random\(|sampleOrders|fakeDelivery|mockZone|fetch\(['"]https?:/
  );
});
