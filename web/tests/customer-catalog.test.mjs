import { includesCode } from './code.mjs';
import { readStyle, assertStyleOrder } from './styles.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
const read = filename => readFile(new URL(`../${filename}`, import.meta.url), 'utf8');

test('catalog toolbar submits supported GET filters and offers the actual six backend sort modes', async () => {
  const s = await read('src/features/catalog/catalog-toolbar.tsx');
  for (const token of [
    'action="/products"',
    'method="GET"',
    'name="q"',
    'name="category"',
    'name="sort_by"',
    "value:'featured'",
    "value:'name_asc'",
    "value:'name_desc'",
    "value:'price_asc'",
    "value:'price_desc'",
    "value:'newest'",
    'categories.map',
    'defaultValue={q}',
    'defaultValue={category}',
    'defaultValue={sortBy}',
  ]) {
    assert.ok(includesCode(s, token), token);
  }
  assert.doesNotMatch(
    s,
    /mockProducts|sampleCategories|fakeStock|Math\.random\(|localStorage|sessionStorage/
  );
});

test('mobile filter drawer is accessible, focus managed, dismissible and does not duplicate form controls', async () => {
  const s = await read('src/features/catalog/catalog-toolbar.tsx');
  for (const token of [
    'aria-expanded={filtersOpen}',
    'aria-controls="ss-catalog-filter-panel"',
    "role={filtersOpen?'dialog':'group'}",
    'aria-modal={filtersOpen||undefined}',
    "event.key==='Escape'",
    "event.key!=='Tab'",
    'panel.querySelectorAll<HTMLElement>',
    "document.body.style.overflow='hidden'",
    'const trigger = triggerRef.current;',
    'trigger?.focus()',
    'aria-label="Close filters"',
  ]) {
    assert.ok(includesCode(s, token), token);
  }
  assert.equal((s.match(/name="category"/g) || []).length, 1);
  assert.equal((s.match(/name="sort_by"/g) || []).length, 1);
});

test('product directory uses live catalog data, normalized query, result counts, removable chips and server pagination', async () => {
  const s = await read('src/app/(customer)/products/page.tsx');
  for (const token of [
    'catalog.categories()',
    'catalog.products({page,pageSize:24,q,category,sortBy})',
    'normalizedQuery(incoming',
    "['q','category','sort_by','page']",
    "routeHref('/products'",
    'total_items.toLocaleString',
    'total_pages',
    'Pagination',
    'activeFilters.map',
    'Clear all filters',
    "categoriesResult.status==='rejected'",
    "productsResult.status==='rejected'",
    'EmptyState',
    'ss-catalog-product-grid',
  ]) {
    assert.ok(includesCode(s, token), token);
  }
  assert.doesNotMatch(s, /mockProducts|sampleProducts|fakeStock|hardcodedProducts|Math\.random\(/);
});

test('product cards expose selected variant context and retain backend-derived prices, stock and cart actions', async () => {
  const tile = await read('src/features/catalog/product-tile.tsx');
  const card = await read('src/features/catalog/cards.tsx');
  for (const token of [
    'chooseVariant(product.variants)',
    'filter(isOrderableVariant)',
    'canQuickAdd',
    'validPurchaseQuantity(sellableChoice,1)',
    'Choose quantity',
    '<AddToCart variant={variant}',
  ]) {
    assert.ok(includesCode(tile, token), token);
  }
  for (const token of [
    'variant?.variant_name',
    'formatPrice(variant.price,variant.currency_code)',
    'variant?.unit_code',
    'primaryMedia(product.images)',
    'storefront-product-link',
    'SafeProductImage',
  ]) {
    assert.ok(includesCode(card, token), token);
  }
  assert.doesNotMatch(tile, /samplePrice|fakeStock|Math\.random\(/);
});

test('detail gallery uses safe media URLs and accessible thumbnail selection', async () => {
  const s = await read('src/features/catalog/product-detail-interactive.tsx');
  for (const token of [
    'safeMediaPath(image.url)',
    'aria-label="Product image gallery"',
    'aria-pressed={image.id===imageId}',
    'setImageId(image.id)',
    'aria-label={`Show product image',
    'ss-product-gallery-fallback',
    'SafeProductImage',
  ]) {
    assert.ok(includesCode(s, token), token);
  }
  assert.doesNotMatch(s, /https?:\/\/|dangerouslySetInnerHTML|data:image/);
});

test('variant and quantity selection preserve price, unit, stock and fractional-quantity rules', async () => {
  const s = await read('src/features/catalog/product-detail-interactive.tsx');
  for (const token of [
    'chooseVariant(product.variants)',
    'formatPrice(selected.price,selected.currency_code)',
    'formatStock(selected)',
    'const orderable=isOrderableVariant(selected)',
    'validPurchaseQuantity(selected,quantityNumber)',
    'available_quantity',
    'quantityStep(next)',
    'aria-invalid={Boolean(selected&&available&&!validQuantity)}',
    'ss-product-quantity-help ss-product-quantity-error',
    'id="ss-product-quantity-error"',
    'AddToCart variant={selected} valid={validQuantity}',
    'returnTo={`/products/${product.slug}`}',
  ]) {
    assert.ok(includesCode(s, token), token);
  }
  assert.match(s, /Maximum currently available/);
  assert.match(s, /Stock is checked again|checked again by the server/);
  assert.doesNotMatch(s, /localStorage|sessionStorage\.setItem|fakeStock|Math\.random\(/);
});

test('detail route keeps product 404 behavior, category breadcrumb and per-product state reset', async () => {
  const s = await read('src/app/(customer)/products/[slug]/page.tsx');
  for (const token of [
    'catalog.product(slug)',
    'if(!product)notFound()',
    'aria-label="Breadcrumb"',
    'href="/products"',
    'product.category.slug',
    '<ProductDetailInteractive key={product.id}',
  ]) {
    assert.ok(includesCode(s, token), token);
  }
});

test('has route loading states for catalog and product detail without invented product data', async () => {
  const list = await read('src/app/(customer)/products/loading.tsx');
  const detail = await read('src/app/(customer)/products/[slug]/loading.tsx');
  assert.match(list, /Loading products/);
  assert.match(list, /ss-catalog-card-skeleton/);
  assert.match(detail, /Loading product details/);
  assert.match(detail, /ss-product-detail-image-skeleton/);
  assert.doesNotMatch(list + detail, /productName|sampleProduct|fakePrice|demoProduct/i);
});

test('styles responsive catalog, product detail, drawer, focus and reduced-motion states inside storefront only', async () => {
  const css = readStyle('customer.css');
  for (const token of [
    '.ss-catalog-page',
    '.ss-catalog-filter-panel.is-open',
    '.ss-catalog-filter-dialog',
    '.ss-catalog-product-grid',
    '.ss-product-detail',
    '.ss-product-gallery-main',
    '.ss-product-quantity-control',
    '@media(max-width:820px)',
    '@media(max-width:560px)',
    '@media(max-width:370px)',
    '@media(prefers-reduced-motion:reduce)',
  ]) {
    assert.ok(includesCode(css, token), token);
  }
  assert.doesNotMatch(css, /(^|\})\s*(body|html|:root)\s*\{/);
  assertStyleOrder('customer.css', 'customer.css');
});
