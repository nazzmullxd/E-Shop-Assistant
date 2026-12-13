import { includesCode } from './code.mjs';
import { readStyle, assertStyleOrder } from './styles.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
const read = filename => readFile(new URL(`../${filename}`, import.meta.url), 'utf8');

test('full storefront shell and homepage use a dedicated scoped final stylesheet', async () => {
  const chrome = await read('src/features/storefront/customer-chrome.tsx');
  const css = readStyle('customer.css');
  assertStyleOrder('manager-workspace.css', 'customer.css');
  assert.match(chrome, /standalone\s*\?\s*'ss-customer-auth-shell'\s*:\s*'ss-storefront'/);
  assert.match(chrome, /authPaths\.has\(pathname\)/);
  assert.match(css, /\.ss-storefront-header/);
  assert.match(css, /\.ss-home-hero/);
  assert.match(css, /@media\s*\(max-width:\s*820px\)/);
  assert.match(css, /@media\s*\(max-width:\s*560px\)/);
  assert.match(css, /@media\s*\(prefers-reduced-motion:\s*reduce\)/);
  assert.match(css, /:focus-visible/);
  assert.doesNotMatch(css, /@import|url\(https?:\/\//i);
});

test('header has real GET search, cart, focus-managed mobile drawer and correct account states', async () => {
  const s = await read('src/features/storefront/customer-header.tsx');
  for (const term of [
    'action="/products"',
    'method="GET"',
    'name="q"',
    'maxLength={100}',
    'href="/cart"',
    'href="/addresses"',
    'useCustomerAuth()',
    "status==='authenticated'",
    "status==='checking'",
    'aria-expanded={menuOpen}',
    'aria-controls="ss-storefront-mobile-menu"',
    'aria-current=',
    "event.key==='Escape'",
    "event.key!=='Tab'",
    'menuClose.current?.focus()',
    'session.logout()',
    'Retry sign out',
  ]) {
    assert.ok(includesCode(s, term), term);
  }
  assert.doesNotMatch(
    s,
    /href="\/manager|Math\.random\(|localStorage|document\.cookie|new WebSocket/
  );
});

test('authenticated links include order history, assistant and customer pages without administrator links', async () => {
  const header = await read('src/features/storefront/customer-header.tsx');
  const footer = await read('src/features/storefront/customer-footer.tsx');
  for (const url of ["href:'/orders'", "href:'/assistant'", "href:'/products'"]) {
    assert.ok(includesCode(header, url), url);
  }
  for (const url of [
    '/products',
    '/cart',
    '/orders',
    '/assistant',
    '/addresses',
    '/login',
    '/register',
  ]) {
    assert.ok(includesCode(footer, `href="${url}"`), url);
  }
  for (const s of [header, footer]) {
    assert.doesNotMatch(s, /\/manager|href=["']https?:|fictitious|placeholder-legal|support@/);
  }
});

test('homepage fetches real categories and products independently, with empty/outage states', async () => {
  const s = await read('src/app/(customer)/page.tsx');
  for (const term of [
    'Promise.allSettled',
    'catalog.categories()',
    "catalog.products({page:1,pageSize:8,sortBy:'featured'})",
    'CategoryCard',
    'ProductTile',
    "categoriesResult.status==='rejected'",
    "productsResult.status==='rejected'",
    'EmptyState',
    'Notice',
    'href="/products"',
  ]) {
    assert.ok(includesCode(s, term), term);
  }
  assert.doesNotMatch(
    s,
    /mockProducts|sampleCategories|fakeStock|Math\.random\(|Date\.now\(|fetch\(['"]http/
  );
});

test('shared cards keep safe image paths, explicit absence placeholder and accessible detail links', async () => {
  const s = await read('src/features/catalog/cards.tsx');
  const media = await read('src/features/catalog/safe-product-image.tsx');
  for (const token of [
    'safeMediaPath(src)',
    'Image unavailable for',
    'No image available',
    'onError={()=>setFailed(safeSrc)}',
  ]) {
    assert.ok(includesCode(media, token), token);
  }
  for (const token of [
    'SafeProductImage',
    'encodeURIComponent(category.slug)',
    'encodeURIComponent(product.slug)',
    'storefront-product-link',
    'ss-storefront-price-unit',
    'In stock',
    'Unavailable',
  ]) {
    assert.ok(includesCode(s, token), token);
  }
  assert.doesNotMatch(
    s,
    /untrustedUrl|dangerouslySetInnerHTML|https?:\/\/unsplash|fakeImage|random/
  );
});

test('product tile shows backend-derived unit/price/stock only; preserves authenticated cart mutation', async () => {
  const s = await read('src/features/catalog/product-tile.tsx');
  for (const token of [
    'chooseVariant(product.variants)',
    'filter(isOrderableVariant)',
    '<AddToCart variant={variant}',
  ]) {
    assert.ok(includesCode(s, token), token);
  }
  const card = await read('src/features/catalog/cards.tsx');
  for (const token of [
    'formatPrice(variant.price,variant.currency_code)',
    'variant?.unit_code',
    'primaryMedia(product.images)',
  ]) {
    assert.ok(includesCode(card, token), token);
  }
  assert.doesNotMatch(s, /samplePrice|placeholderSku|demo|Math\.random/);
});

test('does not edit API, database or old frontend contracts from the customer storefront components', async () => {
  const files = [
    'src/features/storefront/customer-header.tsx',
    'src/features/storefront/customer-footer.tsx',
    'src/app/(customer)/page.tsx',
    'src/features/catalog/cards.tsx',
  ];
  for (const p of files) {
    const s = await read(p);
    assert.doesNotMatch(
      s,
      /\/api\/v1\/admin|NEXT_PUBLIC_API_ORIGIN|migrateDatabase|seedData|localStorage\.setItem|document\.cookie/
    );
  }
});
