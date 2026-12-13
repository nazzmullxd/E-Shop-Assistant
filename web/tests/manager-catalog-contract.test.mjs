import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { resolve, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  CATALOG_PERMISSIONS,
  positiveCatalogId,
  catalogAdminQuery,
  categoryPayload,
  productPayload,
  createCatalogAdminClient,
  CatalogAdminError,
  catalogErrorMessage,
} from '../src/features/catalog/catalog-admin-client.ts';
import { createManagerSession } from '../src/features/auth/manager-session.ts';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const read = p => readFile(join(root, p), 'utf8');
const permissions = Object.values(CATALOG_PERMISSIONS);
const staff = { id: 3, role: 'manager', full_name: 'Authorized manager' };
const reply = (status, payload) => ({
  status,
  ok: status >= 200 && status < 300,
  async text() {
    return JSON.stringify(payload);
  },
});
const envelope = data => ({ data });
const paging = {
  page: 1,
  page_size: 20,
  total_items: 1,
  total_pages: 1,
  has_next: false,
  has_previous: false,
};
const times = { created_at: '2026-11-20T10:00:00Z', updated_at: '2026-11-20T10:00:00Z' };
const category = {
  ...times,
  id: 7,
  name: 'Pantry',
  slug: 'pantry',
  parent_id: null,
  description: null,
  image_url: null,
  sort_order: 0,
  is_active: false,
  is_featured: false,
};
const product = {
  ...times,
  id: 9,
  name: 'Sample',
  slug: 'sample',
  category_id: 7,
  brand: null,
  description: null,
  ingredients: null,
  allergen_information: null,
  storage_instructions: null,
  is_perishable: false,
  requires_expiry_tracking: false,
  is_featured: false,
  is_active: false,
  variants: [
    {
      id: 55,
      variant_name: 'Regular',
      is_default: true,
      is_active: true,
      price: '35.50',
      sku: 'S55',
      unit_code: 'piece',
    },
  ],
  images: [
    {
      id: 6,
      storage_key: 'private/secret/key',
      alt_text: 'A photo',
      sort_order: 0,
      is_primary: true,
    },
  ],
};
const categoryForm = {
  ...category,
  name: ' Pantry ',
  slug: 'pantry',
  parent_id: '',
  sort_order: '0',
  is_featured: true,
  is_active: false,
};
const productForm = {
  ...product,
  slug: 'sample',
  name: ' Sample ',
  category_id: '7',
  brand: '',
  description: '',
  ingredients: '',
  allergen_information: '',
  storage_instructions: '',
  is_perishable: false,
  requires_expiry_tracking: false,
  is_featured: false,
};

function mockServer({ rights = permissions, failPath = null } = {}) {
  const calls = [];
  const fetchImpl = async (url, opts) => {
    calls.push({ url, opts });
    if (url === '/api/v1/auth/staff/login') {
      return reply(200, envelope({ user: staff, access_token: 'private-token' }));
    }
    if (url === '/api/v1/auth/me') return reply(200, envelope(staff));
    if (url === '/api/v1/auth/permissions') {
      return reply(200, envelope({ role: 'manager', permissions: rights }));
    }
    if (url === failPath) {
      return reply(409, {
        error: {
          code: 'CATALOG_CONFLICT',
          message: 'Publishing requires an active default variant.',
        },
      });
    }
    if (url.startsWith('/api/v1/admin/catalog/categories')) {
      if (url.includes('?')) return reply(200, { data: [category], pagination: paging });
      return reply(opts.method === 'POST' ? 201 : 200, envelope(category));
    }
    if (url.startsWith('/api/v1/admin/catalog/products')) {
      if (url.includes('?')) return reply(200, { data: [product], pagination: paging });
      return reply(
        opts.method === 'POST' ? 201 : 200,
        envelope({
          ...product,
          is_active: url.endsWith('/availability') ? JSON.parse(opts.body).is_active : false,
        })
      );
    }
    throw Error('Unexpected URL ' + url);
  };
  return { calls, fetchImpl };
}

const manager = async server => {
  const session = createManagerSession(server.fetchImpl);
  await session.login('test', 'pass');
  return session;
};

test('category and product filters are bounded and use only supported backend query keys', () => {
  assert.equal(
    catalogAdminQuery('categories', {
      page: 2,
      q: ' dry food ',
      status: 'active',
      sort_by: 'name',
      parent_id: '7',
    }),
    'page=2&page_size=20&q=dry+food&is_active=true&sort_by=name&parent_id=7'
  );
  assert.equal(
    catalogAdminQuery('products', {
      page: 3,
      status: 'inactive',
      featured: 'not_featured',
      category_id: 7,
      sort_by: 'created_oldest',
    }),
    'page=3&page_size=20&is_active=false&sort_by=created_oldest&category_id=7&is_featured=false'
  );
  assert.equal(
    catalogAdminQuery('categories', { untrusted: 'token', page: 1 }),
    'page=1&page_size=20&sort_by=sort_order'
  );
  assert.throws(() => catalogAdminQuery('products', { page: -2 }), CatalogAdminError);
  assert.throws(() => catalogAdminQuery('categories', { q: 'z'.repeat(101) }), CatalogAdminError);
  assert.throws(() => catalogAdminQuery('products', { sort_by: 'price_asc' }), CatalogAdminError);
  assert.throws(() => catalogAdminQuery('products', { category_id: '-8' }), CatalogAdminError);
  assert.throws(() => positiveCatalogId('4/../auth'), CatalogAdminError);
});

test('category payload separates editable fields from immutable slug and validates image/path hierarchy inputs', () => {
  const create = categoryPayload(categoryForm);
  assert.equal(create.slug, 'pantry');
  assert.equal(create.name, 'Pantry');
  assert.equal(create.parent_id, null);
  assert.equal(categoryPayload(categoryForm, { editing: true }).slug, undefined);
  for (const bad of [
    'javascript:alert(1)',
    'https://cdn.test/image.png',
    '/media/../secret',
    '/media/%2e%2e/foo',
    '//media/foo',
    '/media/foo?token=secret',
  ]) {
    assert.throws(
      () => categoryPayload({ ...categoryForm, image_url: bad }),
      CatalogAdminError,
      bad
    );
  }
  assert.throws(() => categoryPayload({ ...categoryForm, slug: 'UPPER_CASE' }), CatalogAdminError);
  assert.throws(() => categoryPayload({ ...categoryForm, parent_id: '0' }), CatalogAdminError);
});

test('product creation stays draft-only; editing cannot change slug or activation', () => {
  const create = productPayload(productForm);
  assert.equal(create.slug, 'sample');
  assert.equal(create.category_id, 7);
  assert.equal(create.is_active, undefined);
  const update = productPayload(productForm, { editing: true });
  assert.equal(update.slug, undefined);
  assert.equal(update.is_active, undefined);
  assert.equal(update.description, null);
  assert.throws(() => productPayload({ ...productForm, slug: '../evil' }), CatalogAdminError);
  assert.throws(() => productPayload({ ...productForm, name: ' ' }), CatalogAdminError);
});

test('reads lists, detail and creates/edits using real FastAPI endpoints, bearer and JSON', async () => {
  const backend = mockServer();
  const session = await manager(backend);
  const client = createCatalogAdminClient(session, () => session.snapshot().permissions);
  const categories = await client.categories({ q: 'pantry' });
  assert.equal(categories.data[0].name, 'Pantry');
  assert.equal((await client.category(7)).id, 7);
  await client.createCategory(categoryForm);
  await client.updateCategory(7, categoryForm);
  const products = await client.products({ q: 'sample' });
  assert.equal(products.data[0].id, 9);
  assert.equal((await client.product(9)).slug, 'sample');
  await client.createProduct(productForm);
  await client.updateProduct(9, productForm);
  assert.equal(backend.calls.filter(c => c.url.includes('/admin/catalog/')).length, 8);
  const writes = backend.calls.filter(
    c => ['POST', 'PATCH'].includes(c.opts.method) && c.url.includes('/admin/catalog/')
  );
  assert.deepEqual(
    writes.map(w => w.opts.method),
    ['POST', 'PATCH', 'POST', 'PATCH']
  );
  assert.ok(
    writes.every(
      w =>
        w.opts.headers.Authorization === 'Bearer private-token' &&
        w.opts.credentials === 'include' &&
        w.opts.cache === 'no-store'
    )
  );
  assert.equal(JSON.parse(writes[0].opts.body).slug, 'pantry');
  assert.equal(JSON.parse(writes[1].opts.body).slug, undefined);
  assert.equal(JSON.parse(writes[2].opts.body).is_active, undefined);
  assert.equal(JSON.parse(writes[3].opts.body).slug, undefined);
});

test('publication is a distinct permission-gated PATCH and no publication success is inferred from a conflict', async () => {
  const backend = mockServer();
  const session = await manager(backend);
  const client = createCatalogAdminClient(session, () => session.snapshot().permissions);
  assert.equal((await client.setPublished(9, true)).is_active, true);
  assert.equal((await client.setPublished(9, false)).is_active, false);
  const calls = backend.calls.filter(c => c.url.endsWith('/availability'));
  assert.deepEqual(
    calls.map(c => JSON.parse(c.opts.body)),
    [{ is_active: true }, { is_active: false }]
  );
  await assert.rejects(client.setPublished(9, 'yes'), CatalogAdminError);
  const blocked = mockServer({ failPath: '/api/v1/admin/catalog/products/9/availability' });
  const session2 = await manager(blocked);
  const api2 = createCatalogAdminClient(session2, () => session2.snapshot().permissions);
  await assert.rejects(
    api2.setPublished(9, true),
    err => err.status === 409 && /default variant/.test(err.message)
  );
});

test('read-only manager can list and view but never call frontend write operations', async () => {
  const backend = mockServer({ rights: [CATALOG_PERMISSIONS.read] });
  const session = await manager(backend);
  const client = createCatalogAdminClient(session, () => session.snapshot().permissions);
  assert.equal((await client.categories()).data.length, 1);
  assert.equal((await client.products()).data.length, 1);
  await assert.rejects(client.createCategory(categoryForm), CatalogAdminError);
  await assert.rejects(client.updateCategory(7, categoryForm), CatalogAdminError);
  await assert.rejects(client.createProduct(productForm), CatalogAdminError);
  await assert.rejects(client.updateProduct(9, productForm), CatalogAdminError);
  await assert.rejects(client.setPublished(9, true), CatalogAdminError);
  assert.equal(
    backend.calls.filter(
      c => c.url.includes('/admin/catalog/') && ['POST', 'PATCH'].includes(c.opts.method)
    ).length,
    0
  );
});

test('private image storage keys never enter catalog client result objects', async () => {
  const backend = mockServer();
  const session = await manager(backend);
  const api = createCatalogAdminClient(session, () => session.snapshot().permissions);
  for (const result of [
    (await api.products()).data[0],
    await api.product(9),
    await api.createProduct(productForm),
  ]) {
    assert.equal(JSON.stringify(result).includes('private/secret/key'), false);
    assert.equal('storage_key' in result.images[0], false);
  }
});

test('missing/malformed envelopes reject rather than showing an empty successful list', async () => {
  const session = { request: async () => ({ data: [], pagination: { total_items: '2' } }) };
  await assert.rejects(
    createCatalogAdminClient(session, () => permissions).categories(),
    CatalogAdminError
  );
  assert.match(catalogErrorMessage(new Error('Duplicate slug')), /Duplicate slug/);
});

test('real Next.js manager pages expose server-gated catalog mutations only', async () => {
  const pages = [
    await read('src/app/manager/(workspace)/categories/page.tsx'),
    await read('src/app/manager/(workspace)/products/page.tsx'),
    await read('src/app/manager/(workspace)/products/[id]/page.tsx'),
  ];
  assert.match(pages[0], /CategoryAdmin/);
  assert.match(pages[1], /ProductAdmin/);
  assert.match(pages[2], /ProductDetails/);
  const categoryUI = await read('src/features/catalog/category-admin.tsx');
  const listing = await read('src/features/catalog/product-admin.tsx');
  const detail = await read('src/features/catalog/product-details.tsx');
  assert.match(
    categoryUI,
    /canManage\(user,\s*permissions,\s*CATALOG_PERMISSIONS\.categoryWrite\)/
  );
  assert.match(listing, /canManage\(user,\s*permissions,\s*CATALOG_PERMISSIONS\.productWrite\)/);
  assert.match(detail, /canManage\(user,\s*permissions,\s*CATALOG_PERMISSIONS\.publish\)/);
  assert.match(detail, /setPublished\(\s*productId,\s*active\s*\)/);
  assert.match(detail, /active default variant/);
  for (const txt of [...pages, categoryUI, listing, detail]) {
    assert.doesNotMatch(
      txt,
      /innerHTML|dangerouslySetInnerHTML|localStorage|sessionStorage|storage_key/
    );
  }
});

test('FastAPI 422 validation errors expose a safe field hint; duplicate-slug and category conflicts stay server-authored', async () => {
  const backend = mockServer();
  const session = createManagerSession((url, opts) => {
    if (url === '/api/v1/admin/catalog/categories' && opts.method === 'POST') {
      return Promise.resolve(
        reply(422, {
          error: {
            code: 'VALIDATION_ERROR',
            message: 'One or more request fields are invalid.',
            details: [{ location: ['body', 'slug'], message: 'String should match pattern' }],
          },
        })
      );
    }
    return backend.fetchImpl(url, opts);
  });
  await session.login('manager', 'secret');
  const api = createCatalogAdminClient(session, () => session.snapshot().permissions);
  await assert.rejects(
    api.createCategory(categoryForm),
    e => e.status === 422 && /slug/.test(e.message) && /pattern/.test(e.message)
  );
});
