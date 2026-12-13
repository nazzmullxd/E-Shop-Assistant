import test from 'node:test';
import assert from 'node:assert/strict';
import { isPagination } from '../src/lib/wire-validation.ts';
import { createCatalogClient, CatalogError } from '../src/features/catalog/catalog-client.ts';
import {
  createCatalogAdminClient,
  CATALOG_PERMISSIONS,
  CatalogAdminError,
  safeAdminVariant,
  safeAdminImage,
} from '../src/features/catalog/catalog-admin-client.ts';
import {
  createInventoryClient,
  INVENTORY_PERMISSIONS,
  InventoryError,
  validatedStockAttempt,
} from '../src/features/inventory/inventory-client.ts';
import {
  checkedDeliveryQueue,
  ManagerOrderError,
} from '../src/features/orders/order-delivery-client.ts';
const time = '2026-11-20T10:00:00Z';
const page = {
  page: 1,
  page_size: 20,
  total_items: 1,
  total_pages: 1,
  has_next: false,
  has_previous: false,
};
const category = {
  id: 7,
  name: 'Pantry',
  slug: 'pantry',
  parent_id: null,
  description: null,
  image_url: null,
  sort_order: 0,
  is_featured: false,
  is_active: true,
  created_at: time,
  updated_at: time,
};
const batch = {
  id: 50,
  variant_id: 7,
  batch_code: null,
  received_quantity: '10.000',
  remaining_quantity: '7.000',
  received_at: time,
  created_at: time,
  expiry_date: null,
  status: 'available',
  supplier_reference: null,
};
const movement = {
  id: 2,
  variant_id: 7,
  batch_id: 50,
  movement_type: 'receipt',
  quantity_delta: '10.000',
  quantity_after: '10.000',
  reason: null,
  order_id: null,
  actor_user_id: null,
  created_at: time,
};
const inv = payload =>
  createInventoryClient({ request: async () => payload }, () =>
    Object.values(INVENTORY_PERMISSIONS)
  );
test('shared pagination rejects missing, coerced and out-of-range metadata', () => {
  assert.equal(isPagination(page), true);
  for (const patch of [
    { page_size: undefined },
    { page_size: 101 },
    { page: '1' },
    { total_items: -1 },
    { has_next: 0 },
  ]) {
    assert.equal(isPagination({ ...page, ...patch }), false);
  }
});
test('public category response checks declared fields instead of treating missing state as valid', async () => {
  const row = {
    id: 7,
    name: 'Pantry',
    slug: 'pantry',
    image_url: null,
    parent_id: null,
    description: null,
    is_featured: false,
    product_count: 1,
  };
  const client = value =>
    createCatalogClient(
      async () => ({ ok: true, status: 200, json: async () => ({ data: [value] }) }),
      'http://api:8000'
    );
  assert.deepEqual(await client(row).categories(), [row]);
  for (const patch of [{ product_count: '1' }, { parent_id: '7' }, { is_featured: 'false' }]) {
    await assert.rejects(client({ ...row, ...patch }).categories(), CatalogError);
  }
});
test('manager catalog rejects wrong record IDs and malformed list metadata', async () => {
  const api = payload =>
    createCatalogAdminClient({ request: async () => payload }, () =>
      Object.values(CATALOG_PERMISSIONS)
    );
  assert.equal((await api({ data: category }).category(7)).id, 7);
  await assert.rejects(api({ data: category }).category(8), CatalogAdminError);
  await assert.rejects(
    api({ data: [category], pagination: { ...page, page_size: 0 } }).categories(),
    CatalogAdminError
  );
  await assert.rejects(
    api({ data: { ...category, is_active: 'true' } }).category(7),
    CatalogAdminError
  );
});
test('variant and image records reject incorrect IDs and malformed fields, preserve nullable SKU', () => {
  const variant = {
    id: 3,
    product_id: 7,
    sku: null,
    barcode: null,
    variant_name: 'Small',
    unit_code: 'piece',
    package_content_quantity: null,
    package_content_unit_code: null,
    price: '19.95',
    compare_at_price: null,
    reorder_level: '0.000',
    allow_fractional_quantity: false,
    is_default: true,
    is_active: true,
  };
  assert.equal(safeAdminVariant(variant, 7, 3).sku, null);
  assert.throws(() => safeAdminVariant(variant, 7, 4), CatalogAdminError);
  assert.throws(() => safeAdminVariant({ ...variant, is_active: 'false' }, 7), CatalogAdminError);
  assert.throws(() => safeAdminVariant({ ...variant, price: 'NaN' }, 7), CatalogAdminError);
  const image = {
    id: 8,
    product_id: 7,
    alt_text: null,
    sort_order: 0,
    is_primary: true,
    storage_key: 'private',
  };
  assert.equal('storage_key' in safeAdminImage(image, 7, 8), false);
  assert.throws(() => safeAdminImage(image, 7, 9), CatalogAdminError);
  assert.throws(() => safeAdminImage({ ...image, sort_order: '0' }, 7), CatalogAdminError);
});
test('inventory rejects malformed quantities, wrong batch IDs and wrong variant IDs', async () => {
  assert.equal((await inv({ data: batch }).batch(50)).id, 50);
  await assert.rejects(inv({ data: batch }).batch(51), InventoryError);
  await assert.rejects(
    inv({ data: { ...batch, remaining_quantity: 7 } }).batch(50),
    InventoryError
  );
  await assert.rejects(inv({ data: [batch], pagination: page }).batches(8), InventoryError);
  await assert.rejects(
    inv({ data: [{ ...movement, quantity_delta: '0' }], pagination: page }).movements(),
    InventoryError
  );
});
test('inventory write responses must be correlated and contain confirmed result flags', async () => {
  const form = {
    quantity: '10',
    batch_code: '',
    expiry_date: '',
    supplier_reference: '',
    status: 'available',
  };
  const response = { batch, movement, replayed: false };
  assert.equal((await inv({ data: response }).receive(7, form, 'stock-12345678')).replayed, false);
  for (const bad of [
    { ...response, replayed: 'false' },
    { ...response, movement: { ...movement, batch_id: 51 } },
    { ...response, batch: { ...batch, variant_id: 8 }, movement: { ...movement, variant_id: 8 } },
  ]) {
    await assert.rejects(inv({ data: bad }).receive(7, form, 'stock-12345678'), InventoryError);
  }
  assert.throws(
    () =>
      validatedStockAttempt({
        kind: 'receipt',
        key: ['stock-12345678'],
        startedAt: 1,
        payload: {},
      }),
    InventoryError
  );
});
test('delivery queue keeps its existing strict page arithmetic and domain errors', () => {
  for (const payload of [null, [], {}, { data: [], pagination: { ...page, total_pages: 3 } }]) {
    assert.throws(() => checkedDeliveryQueue(payload), ManagerOrderError);
  }
});
