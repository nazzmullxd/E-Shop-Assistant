import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createMutationGate } from '../src/lib/mutation-gate.ts';
const deferred = () => {
  let resolve;
  let reject;
  const promise = new Promise((yes, no) => {
    resolve = yes;
    reject = no;
  });
  return { promise, resolve, reject };
};
const observer = () => {
  const events = [];
  return {
    events,
    callbacks: {
      pending: value => events.push(['pending', value]),
      success: value => events.push(['success', value]),
      error: error => events.push(['error', error.message]),
      settled: () => events.push(['settled']),
    },
  };
};
test('duplicate synchronous submissions do not execute a second API write', async () => {
  const gate = createMutationGate();
  const work = deferred();
  const first = observer();
  const second = observer();
  let calls = 0;
  const flight = gate.run(() => {
    calls++;
    return work.promise;
  }, first.callbacks);
  await gate.run(async () => {
    calls++;
    return 2;
  }, second.callbacks);
  assert.equal(calls, 1);
  assert.deepEqual(second.events, []);
  work.resolve(1);
  await flight;
  assert.deepEqual(first.events, [
    ['pending', true],
    ['success', 1],
    ['pending', false],
    ['settled'],
  ]);
  await gate.run(async () => 3, second.callbacks);
  assert.deepEqual(second.events, [
    ['pending', true],
    ['success', 3],
    ['pending', false],
    ['settled'],
  ]);
});
test('rejected writes emit errors once, never retry and release the pending lock', async () => {
  const gate = createMutationGate();
  const view = observer();
  let calls = 0;
  await gate.run(async () => {
    calls++;
    throw new Error('network failure');
  }, view.callbacks);
  assert.equal(calls, 1);
  assert.deepEqual(view.events, [
    ['pending', true],
    ['error', 'network failure'],
    ['pending', false],
    ['settled'],
  ]);
  const next = observer();
  await gate.run(async () => true, next.callbacks);
  assert.equal(next.events[1][0], 'success');
});
test('invalidated success cannot update new scope or unlock its pending request', async () => {
  const gate = createMutationGate();
  const old = deferred();
  const fresh = deferred();
  const a = observer();
  const b = observer();
  const c = observer();
  const previous = gate.run(() => old.promise, a.callbacks);
  gate.invalidate();
  const current = gate.run(() => fresh.promise, b.callbacks);
  old.resolve('old');
  await previous;
  assert.deepEqual(a.events, [['pending', true]]);
  await gate.run(async () => 0, c.callbacks);
  assert.deepEqual(c.events, []);
  fresh.resolve('fresh');
  await current;
  assert.deepEqual(b.events, [
    ['pending', true],
    ['success', 'fresh'],
    ['pending', false],
    ['settled'],
  ]);
});
test('invalidated rejection cannot display a stale error or run settlement', async () => {
  const gate = createMutationGate();
  const work = deferred();
  const view = observer();
  const pending = gate.run(() => work.promise, view.callbacks);
  gate.invalidate();
  work.reject(new Error('old failure'));
  await pending;
  assert.deepEqual(view.events, [['pending', true]]);
});
test('ordinary catalog writes reuse the gate; sensitive transactional controllers do not', () => {
  const read = path => readFileSync(new URL(`../src/${path}`, import.meta.url), 'utf8');
  for (const name of [
    'category-admin',
    'product-admin',
    'product-details',
    'product-variants',
    'product-images',
  ]) {
    assert.match(read(`features/catalog/${name}.tsx`), /useMutation\(/);
  }
  for (const name of ['product-variants', 'product-images']) {
    assert.match(read(`features/catalog/${name}.tsx`), /useResource\(/);
  }
  for (const name of [
    'features/checkout/checkout-panel',
    'features/orders/order-detail-panel',
    'features/assistant/assistant-panel',
    'features/inventory/inventory-panel',
    'features/orders/manager-delivery-panel',
    'features/orders/manager-order-detail',
  ]) {
    assert.doesNotMatch(read(`${name}.tsx`), /useMutation\(/);
  }
  const detail = read('features/catalog/product-details.tsx');
  assert.match(detail, /busy\s*=\s*ownBusy\s*\|\|\s*childBusy/);
  assert.equal((detail.match(/onBusyChange=\{setChildBusy\}/g) || []).length, 2);
  assert.match(
    detail,
    /aria-disabled=\{busy\}\s+onClick=\{\(\)\s*=>\s*\{\s*if\s*\(!busy\)\s*setTab/
  );
  assert.match(read('features/catalog/product-images.tsx'), /Upload status may be uncertain/);
  assert.match(read('lib/use-mutation.ts'), /gate\.invalidate\(\)/);
});

test('publication and order cancellation buttons retain explicit sensitive variants', () => {
  const source = path => readFileSync(new URL(`../src/${path}`, import.meta.url), 'utf8');
  const product = source('features/catalog/product-details.tsx');
  const order = source('features/orders/manager-order-detail.tsx');
  assert.match(
    product,
    /<TableButton\s+type="button"\s+variant=\{product\.is_active\s*\?\s*'danger'\s*:\s*'primary'\}/
  );
  assert.match(
    order,
    /<TableButton\s+type="submit"\s+variant=\{action\s*===\s*'cancel'\s*\?\s*'danger'\s*:\s*'primary'\}/
  );
});
