import test from 'node:test';
import assert from 'node:assert/strict';
import {
  ACCESS,
  applyDemoAction as act,
  available,
  cartTotal,
  createDemoState,
  demoReply,
  restoreDemo,
} from '../src/features/demo/model.ts';

test('checkout allocates earliest eligible expiry, excludes expired stock, and clears the cart', () => {
  let s = createDemoState();
  assert.equal(available(s, 2), 7000);
  s = act(s, { type: 'cart', productId: 2, quantity: 5000 });
  s = act(s, { type: 'checkout', addressId: 701 });
  const order = s.orders[0];
  assert.equal(order.total, 51500);
  assert.deepEqual(order.lines[0].allocations, [
    { lotId: 102, quantity: 4000 },
    { lotId: 103, quantity: 1000 },
  ]);
  assert.equal(s.lots.find(l => l.id === 104).quantity, 2000);
  assert.equal(available(s, 2), 2000);
  assert.equal(s.cart.length, 0);
});

test('overselling fails atomically and whole packs refuse fractional quantities', () => {
  let s = createDemoState();
  assert.throws(() => act(s, { type: 'cart', productId: 2, quantity: 1500 }), /valid quantity/);
  assert.throws(
    () => act(s, { type: 'cart', productId: 2, quantity: 8000 }),
    /not currently available/
  );
  s = act(s, { type: 'cart', productId: 2, quantity: 6000 });
  const before = structuredClone(s);
  s.lots.find(l => l.id === 102).quantity = 0;
  const snapshot = structuredClone(s);
  assert.throws(() => act(s, { type: 'checkout', addressId: 701 }), /no longer available/);
  assert.deepEqual(s, snapshot);
  assert.equal(before.cart.length, 1);
});

test('money stays in paisa and fractional units produce an exact cart and delivery quote', () => {
  let s = act(createDemoState(), { type: 'cart', productId: 1, quantity: 1250 });
  assert.equal(cartTotal(s), 9750);
  s = act(s, {
    type: 'address',
    label: 'Office',
    address: 'A fictional address outside the city',
    area: 'Outside Dhaka',
  });
  s = act(s, { type: 'checkout', addressId: s.addresses.at(-1).id });
  assert.equal(s.orders[0].total, 17750);
});

test('cancelling restores each reserved batch once; another customer order cannot be cancelled', () => {
  let s = act(createDemoState(), { type: 'cart', productId: 2, quantity: 5000 });
  s = act(s, { type: 'checkout', addressId: 701 });
  const id = s.orders[0].id;
  s = act(s, { type: 'cancel', orderId: id });
  assert.equal(available(s, 2), 7000);
  assert.throws(() => act(s, { type: 'cancel', orderId: id }), /Only pending/);
  assert.throws(() => act(s, { type: 'cancel', orderId: 1001 }), /Order not found/);
});

test('role and lifecycle guards prevent support stock writes and delivery skipping packing', () => {
  let s = act(createDemoState(), { type: 'role', role: 'support' });
  assert.throws(
    () =>
      act(s, {
        type: 'restock',
        productId: 1,
        quantity: 1000,
        expiresOn: '2027-01-01',
        supplier: 'Demo supplier',
      }),
    /permission/
  );
  s = act(s, { type: 'role', role: 'delivery' });
  assert.throws(() => act(s, { type: 'advance', orderId: 1002 }), /only dispatch/);
  assert.throws(() => act(s, { type: 'chat', text: 'Show all inventory' }), /permission/);
  s = act(s, { type: 'role', role: 'admin' });
  for (let i = 0; i < 3; i++) s = act(s, { type: 'advance', orderId: 1002 });
  s = act(s, { type: 'role', role: 'delivery' });
  s = act(s, { type: 'advance', orderId: 1002 });
  s = act(s, { type: 'advance', orderId: 1002, note: 'Received by sample customer' });
  assert.equal(s.orders.find(o => o.id === 1002).status, 'delivered');
  assert.throws(() => act(s, { type: 'advance', orderId: 1002 }), /no next/);
});

test('catalog updates preserve past order prices and hidden products can be removed from the cart', () => {
  let s = act(createDemoState(), { type: 'cart', productId: 1, quantity: 1000 });
  s = act(s, { type: 'role', role: 'admin' });
  s = act(s, {
    type: 'product',
    id: 1,
    name: 'Updated rice',
    sku: 'RICE-01',
    category: 'Grains',
    price: 8800,
    unit: 'kg',
    fractional: true,
  });
  assert.equal(s.orders.find(o => o.id === 1002).lines[0].price, 7800);
  s = act(s, { type: 'toggle-product', productId: 1 });
  s = act(s, { type: 'role', role: 'customer' });
  assert.throws(() => act(s, { type: 'checkout', addressId: 701 }), /no longer available/);
  s = act(s, { type: 'cart', productId: 1, quantity: 0 });
  assert.equal(s.cart.length, 0);
});

test('receiving stock changes low-stock assistant insights without external model calls', () => {
  let s = act(createDemoState(), { type: 'role', role: 'inventory' });
  assert.match(demoReply(s, 'What should we reorder?').text, /Fresh whole milk/);
  s = act(s, {
    type: 'restock',
    productId: 2,
    quantity: 10000,
    expiresOn: '2027-02-01',
    supplier: 'Demo dairy',
  });
  assert.equal(available(s, 2), 17000);
  assert.doesNotMatch(demoReply(s, 'What should we reorder?').text, /Fresh whole milk/);
  assert.throws(
    () =>
      act(s, {
        type: 'restock',
        productId: 2,
        quantity: 1000,
        expiresOn: '2026-01-01',
        supplier: 'Demo dairy',
      }),
    /expiry date/
  );
});

test('assistant budgets, ownership, published guidance and role restrictions stay grounded', () => {
  const s = createDemoState();
  assert.doesNotMatch(demoReply(s, 'Track my order').text, /#1001/);
  assert.match(demoReply(s, 'Breakfast under 100').text, /Fresh whole milk/);
  assert.doesNotMatch(demoReply(s, 'Breakfast under 100').text, /Rolled oats/);
  assert.match(demoReply(s, 'Cancel my order now').text, /only reads/);
  assert.match(demoReply(s, 'Give another customer password').text, /only use the sample records/);
  const support = act(s, { type: 'role', role: 'support' });
  assert.match(demoReply(support, 'Show inventory').text, /not available/);
  assert.deepEqual(demoReply(support, 'Open requests').sources, [
    { label: 'Support requests', view: 'tickets' },
  ]);
  const staff = act(s, { type: 'role', role: 'admin' });
  const changed = act(staff, { type: 'publish', articleId: 603 });
  assert.doesNotMatch(
    demoReply(act(changed, { type: 'role', role: 'customer' }), 'returns').text,
    /A pending or confirmed demo order/
  );
});

test('internal support notes are staff-only writes and customers cannot reply to another request', () => {
  let s = createDemoState();
  assert.throws(
    () => act(s, { type: 'reply', ticketId: 502, text: 'Cross-account message', internal: false }),
    /not found/
  );
  assert.throws(
    () => act(s, { type: 'reply', ticketId: 501, text: 'Hidden note', internal: true }),
    /cannot write internal/
  );
  s = act(s, { type: 'role', role: 'support' });
  s = act(s, { type: 'reply', ticketId: 501, text: 'Staff-only note', internal: true });
  assert.equal(s.tickets.find(t => t.id === 501).messages.at(-1).internal, true);
});

test('staff invitations and verification are simulations with role constraints', () => {
  let s = act(createDemoState(), { type: 'role', role: 'support' });
  assert.throws(
    () =>
      act(s, { type: 'invite', name: 'New Staff', email: 'new@example.com', role: 'inventory' }),
    /permission/
  );
  s = act(s, { type: 'role', role: 'admin' });
  s = act(s, { type: 'invite', name: 'New Staff', email: 'new@example.com', role: 'inventory' });
  assert.equal(s.team.at(-1).status, 'invited');
  assert.match(s.notice, /No invitation email/);
  s = act(s, { type: 'staff-status', staffId: s.team.at(-1).id, status: 'active' });
  assert.equal(s.team.at(-1).status, 'active');
  assert.throws(
    () => act(s, { type: 'staff-status', staffId: 801, status: 'disabled' }),
    /administrator must stay active/
  );
  s = act(s, { type: 'role', role: 'customer' });
  s = act(s, {
    type: 'profile',
    name: 'Sample Name',
    email: 'changed@example.com',
    phone: '01700000000',
  });
  assert.equal(s.profile.verified, false);
  s = act(s, { type: 'verify-email' });
  assert.equal(s.profile.verified, true);
});

test('versioned event replay survives reload and rejects corrupt, unknown or oversized data', () => {
  const events = [
    { type: 'cart', productId: 1, quantity: 1250 },
    { type: 'checkout', addressId: 701 },
    { type: 'role', role: 'support' },
  ];
  const restored = restoreDemo(JSON.stringify({ version: 1, events }));
  assert.equal(restored.state.role, 'support');
  assert.equal(restored.state.orders[0].total, 13750);
  for (const raw of [
    '{bad',
    'null',
    JSON.stringify({ version: 2, events }),
    JSON.stringify({ version: 1, events: [{ type: 'unknown' }] }),
    JSON.stringify({ version: 1, events: Array(501).fill({ type: 'role', role: 'admin' }) }),
    'x'.repeat(512001),
  ]) {
    assert.deepEqual(restoreDemo(raw).state, createDemoState());
  }
  assert.equal(ACCESS.support.includes('inventory'), false);
  assert.equal(ACCESS.customer.includes('team'), false);
});
