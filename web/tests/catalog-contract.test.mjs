import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { dirname, join, resolve } from 'node:path';
import {
  CatalogError,
  catalogQuery,
  chooseVariant,
  primaryMedia,
  formatPrice,
  formatStock,
  nextCartQuantity,
  createCatalogClient,
  quantityStep,
  isOrderableVariant,
  validPurchaseQuantity,
  formatCompareAt,
} from '../src/features/catalog/catalog-client.ts';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const source = async p => readFile(join(root, p), 'utf8');
const category = {
  id: 11,
  name: 'Grains',
  slug: 'grains',
  image_url: '/media/categories/grains.png',
  parent_id: null,
  description: null,
  is_featured: true,
  product_count: 1,
};
const variants = [
  {
    id: 52,
    variant_name: 'Small',
    unit_code: 'kg',
    price: '60.00',
    currency_code: 'BDT',
    compare_at_price: '65.00',
    available_quantity: '0.000',
    is_available: false,
    is_default: true,
    allow_fractional_quantity: true,
    package_content_quantity: null,
    package_content_unit_code: null,
  },
  {
    id: 53,
    variant_name: 'Large',
    unit_code: 'kg',
    price: '125.00',
    currency_code: 'BDT',
    compare_at_price: '140.00',
    available_quantity: '3.500',
    is_available: true,
    is_default: false,
    allow_fractional_quantity: true,
    package_content_quantity: '2.000',
    package_content_unit_code: 'kg',
  },
];
const product = {
  id: 21,
  slug: 'organic-rice',
  name: 'Organic rice',
  brand: 'Sample Brand',
  description: 'Accurate ingredient information',
  ingredients: 'Rice',
  allergen_information: null,
  storage_instructions: 'Cool dry place',
  is_perishable: false,
  requires_expiry_tracking: false,
  is_featured: true,
  category: { id: 11, name: 'Grains', slug: 'grains', image_url: '/media/categories/grains.png' },
  images: [
    {
      id: 9,
      url: '/api/v1/media/product-images/9',
      alt_text: 'Rice package',
      is_primary: true,
      sort_order: 0,
    },
  ],
  variants,
};
const page = {
  page: 2,
  page_size: 24,
  total_items: 25,
  total_pages: 2,
  has_next: false,
  has_previous: true,
};
const reply = (status, data) => ({
  status,
  ok: status >= 200 && status < 300,
  async json() {
    return data;
  },
});

test('builds FastAPI-only, bounded, bookmarkable catalog queries', () => {
  assert.equal(
    catalogQuery({ page: 2, pageSize: 24, q: '  rice ', category: 'grains', sortBy: 'price_asc' }),
    'page=2&page_size=24&sort_by=price_asc&q=rice&category=grains'
  );
  assert.equal(
    catalogQuery({ page: -99, pageSize: 200, sortBy: 'drop table' }),
    'page=1&page_size=100&sort_by=featured'
  );
  assert.equal(
    catalogQuery({ page: 100001, pageSize: 0 }),
    'page=100000&page_size=24&sort_by=featured'
  );
});

test('reads real FastAPI envelope formats, query pagination, no cache and no bearer', async () => {
  const calls = [];
  const api = createCatalogClient(async (uri, opts) => {
    calls.push({ uri, opts });
    if (uri.endsWith('/categories')) return reply(200, { data: [category] });
    if (uri.includes('/products?')) return reply(200, { data: [product], pagination: page });
    if (uri.endsWith('/products/organic-rice')) return reply(200, { data: product });
    throw new Error(uri);
  }, 'http://127.0.0.1:8000');
  assert.equal((await api.categories())[0].product_count, 1);
  assert.equal((await api.products({ page: 2, q: 'rice' })).pagination.has_previous, true);
  assert.equal((await api.product('organic-rice')).variants[0].is_default, true);
  assert.equal(calls.length, 3);
  assert.ok(
    calls.every(
      call =>
        call.opts.method === 'GET' &&
        call.opts.cache === 'no-store' &&
        !('Authorization' in call.opts.headers) &&
        call.uri.startsWith('http://127.0.0.1:8000/api/v1/')
    )
  );
  assert.match(calls[1].uri, /page=2&page_size=24&sort_by=featured&q=rice/);
});

test('404 product and blocked slug are not mistaken for a valid product', async () => {
  let count = 0;
  const api = createCatalogClient(async () => {
    count++;
    return reply(404, { error: { code: 'NOT_FOUND' } });
  }, 'http://api:8000');
  assert.equal(await api.product('inactive-product'), null);
  assert.equal(await api.product('../../private'), null);
  assert.equal(await api.product('%2Fcart'), null);
  assert.equal(count, 1);
});

test('category 404, upstream 500, bad JSON and network errors stay visible, never become empty inventory', async () => {
  await assert.rejects(
    createCatalogClient(async () => reply(404, {}), 'http://api:8000').products({
      category: 'gone',
    }),
    e => e.status === 404
  );
  await assert.rejects(
    createCatalogClient(async () => reply(503, {}), 'http://api:8000').categories(),
    e => e.status === 503
  );
  await assert.rejects(
    createCatalogClient(
      async () => reply(200, { data: [{ id: 1 }] }),
      'http://api:8000'
    ).categories(),
    CatalogError
  );
  await assert.rejects(
    createCatalogClient(async () => {
      throw Error('offline');
    }, 'http://api:8000').categories(),
    /unavailable/
  );
  await assert.rejects(
    createCatalogClient(
      async () => ({
        status: 200,
        ok: true,
        json: async () => {
          throw Error('invalid');
        },
      }),
      'http://api:8000'
    ).categories(),
    /invalid response/
  );
  assert.throws(() => createCatalogClient(fetch, 'file:///tmp'), /HTTP/);
});

test('variant selection prefers available inventory, preserves API money and current stock', () => {
  assert.equal(chooseVariant(variants)?.id, 53);
  assert.equal(formatPrice('125.00', 'BDT')?.includes('125'), true);
  assert.equal(formatPrice('bad input', 'BDT'), null);
  assert.equal(formatPrice('125.00', 'NOT-A-CURRENCY'), null);
  assert.equal(formatStock(variants[0]), 'Currently unavailable');
  assert.match(formatStock(variants[1]), /3\.5 kg available/);
  assert.equal(primaryMedia(product.images), '/api/v1/media/product-images/9');
  assert.equal(
    primaryMedia([
      { id: 1, is_primary: true, url: 'https://outside.invalid/path' },
      { id: 2, url: '/media/categories/ok.png' },
    ]),
    '/media/categories/ok.png'
  );
  assert.equal(primaryMedia([{ id: 1, url: '/media/../secret.png' }]), null);
});

test('cart upsert uses existing quantity + requested amount; fractional rules and stock enforced', () => {
  assert.equal(nextCartQuantity('0.500', '1.250', variants[1]), '1.750');
  assert.equal(
    nextCartQuantity('1', '1', {
      ...variants[1],
      allow_fractional_quantity: false,
      available_quantity: '10',
    }),
    '2'
  );
  assert.throws(() => nextCartQuantity('3.0', '1', variants[1]), /valid quantity/);
  assert.throws(
    () => nextCartQuantity('0', '0.1', { ...variants[1], allow_fractional_quantity: false }),
    /valid quantity/
  );
  assert.throws(() => nextCartQuantity('0', '0.0001', variants[1]), /valid quantity/);
});

test('pages use actual catalog endpoint results and product image guards, no hardcoded product lists', async () => {
  const home = await source('src/app/(customer)/page.tsx');
  const listing = await source('src/app/(customer)/products/page.tsx');
  const detail = await source('src/app/(customer)/products/[slug]/page.tsx');
  const purchase = await source('src/features/cart/add-to-cart.tsx');
  const server = await source('src/features/catalog/catalog-server.ts');
  const gallery = await source('src/features/catalog/product-detail-interactive.tsx');
  assert.match(home, /catalog\.categories\(\)/);
  assert.match(home, /catalog\.products\(/);
  assert.match(listing, /catalog\.products\(/);
  assert.match(listing, /normalizedQuery/);
  assert.match(listing, /Pagination/);
  assert.match(detail, /catalog\.product\(slug\)/);
  assert.match(detail, /notFound\(\)/);
  assert.match(gallery, /safeMediaPath/);
  assert.match(gallery, /allow_fractional_quantity/);
  assert.match(purchase, /createCartClient/);
  assert.match(purchase, /cartClient\.getCart\(\)/);
  assert.match(purchase, /cartClient\.setQuantity\(/);
  assert.match(purchase, /queueCartMutation/);
  assert.match(purchase, /customerLoginHref/);
  assert.doesNotMatch(purchase, /localStorage|sessionStorage\.setItem/);
  assert.match(purchase, /savePurchaseIntent\(window\.sessionStorage/);
  assert.match(server, /resolveApiOrigin/);
  assert.doesNotMatch(home, /Category cards will appear|Featured product cards will appear/);
  assert.doesNotMatch(listing, /Product results are not loaded/);
  assert.doesNotMatch(detail, /Stock, variants, images and prices will be loaded/);
  assert.match(await source('next.config.ts'), /\/media\/:path\*/);
});

test('catalog purchase rules agree for cards, detail and add-to-cart entry', () => {
  const fractional = { ...variants[1], available_quantity: '0.500' };
  const whole = { ...fractional, allow_fractional_quantity: false };
  assert.equal(quantityStep(fractional), 0.001);
  assert.equal(quantityStep(whole), 1);
  assert.equal(isOrderableVariant(fractional), true);
  assert.equal(isOrderableVariant(whole), false);
  assert.equal(isOrderableVariant(null), false);
  for (const invalid of [0, -1, 0.0001, 0.1234, 0.501, 1, NaN, Infinity]) {
    assert.equal(validPurchaseQuantity(fractional, invalid), false);
  }
  assert.equal(validPurchaseQuantity(fractional, 0.001), true);
  assert.equal(validPurchaseQuantity(fractional, 0.5), true);
  assert.equal(validPurchaseQuantity({ ...whole, available_quantity: '2' }, 1.5), false);
  assert.equal(validPurchaseQuantity({ ...whole, available_quantity: '2' }, 2), true);
  assert.equal(validPurchaseQuantity({ ...fractional, is_available: false }, 0.5), false);
});

test('compare-at display is consistent and only displays a genuine higher price', () => {
  assert.equal(formatCompareAt(variants[1]), formatPrice('140.00', 'BDT'));
  for (const price of [null, '125.00', '100.00']) {
    assert.equal(formatCompareAt({ ...variants[1], compare_at_price: price }), null);
  }
  assert.equal(formatCompareAt(null), null);
});
