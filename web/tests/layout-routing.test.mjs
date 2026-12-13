import { includesCode } from './code.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile, stat } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { dirname, resolve, join } from 'node:path';
import { routeHref, normalizedQuery, safeMediaPath } from '../src/lib/route-query.ts';
const here = dirname(fileURLToPath(import.meta.url));
const next = resolve(here, '..');
const read = async path => readFile(join(next, path), 'utf8');
const routes = JSON.parse(await read('tests/fixtures/routes.json'));
test('every current customer and staff route has its documented page entry', async () => {
  assert.equal(routes.length, 36);
  assert.equal(new Set(routes.map(row => row.next)).size, routes.length);
  for (const row of routes) {
    assert.equal((await stat(join(next, row.source))).isFile(), true, row.source);
    assert.equal(
      row.domain,
      row.next === '/demo' ? 'demo' : row.next.startsWith('/manager') ? 'manager' : 'customer'
    );
  }
});

test('no links inside Next layout use the old hash router', async () => {
  for (const path of [
    'src/features/storefront/customer-header.tsx',
    'src/features/storefront/customer-footer.tsx',
    'src/features/workspace/manager-shell.tsx',
    'src/app/(customer)/page.tsx',
  ]) {
    const source = await read(path);
    assert.doesNotMatch(source, /href=[{]?['"`]#\//);
  }
});
test('navigation includes keyboard skip link, meaningful current page, accessible collapse toggle', async () => {
  assert.match(await read('src/app/layout.tsx'), /href="#main-content"/);
  const nav = await read('src/features/storefront/customer-header.tsx');
  assert.match(nav, /aria-expanded=\{menuOpen\}/);
  assert.match(nav, /aria-controls="ss-storefront-mobile-menu"/);
  assert.match(nav, /aria-current=/);
  assert.match(nav, /usePathname\(\)/);
  assert.match(await read('src/features/workspace/manager-shell.tsx'), /aria-current=/);
});
test('required layout, safe state, and shared components are implemented', async () => {
  for (const path of [
    'src/app/(customer)/layout.tsx',
    'src/app/manager/(workspace)/layout.tsx',
    'src/app/(customer)/loading.tsx',
    'src/app/(customer)/error.tsx',
    'src/app/(customer)/not-found.tsx',
    'src/app/manager/(workspace)/loading.tsx',
    'src/app/manager/(workspace)/error.tsx',
    'src/app/manager/(workspace)/not-found.tsx',
    'src/features/catalog/cards.tsx',
    'src/components/forms.tsx',
    'src/components/pagination.tsx',
    'src/components/states.tsx',
  ]) {
    assert.equal((await stat(join(next, path))).isFile(), true, path);
  }
});
test('catalog pagination preserves recognized filters, strips unrelated keys', () => {
  const href = routeHref('/products', 'q=abc&category=rice&sort_by=newest&page=2&password=secret', {
    page: 3,
  });
  assert.equal(href, '/products?q=abc&category=rice&sort_by=newest&page=3');
  assert.equal(
    routeHref('/products', 'sort_by=javascript%3Aalert(1)&page=-3&redirect=https://evil'),
    '/products'
  );
  assert.throws(() => routeHref('https://evil.test', ''), /Unsupported route/);
});
test('checkout, assistant and manager pagination keep only allowed query context', () => {
  assert.equal(routeHref('/checkout', 'address_id=7&role=admin'), '/checkout?address_id=7');
  assert.equal(
    routeHref('/assistant', 'conversation_id=99&token=secret'),
    '/assistant?conversation_id=99'
  );
  assert.equal(
    routeHref('/manager/orders', 'status=pending&page=2&key=private', { page: 3 }),
    '/manager/orders?status=pending&page=3'
  );
  assert.equal(
    routeHref('/manager/categories', 'q=tools&edit=3&page=2'),
    '/manager/categories?q=tools&page=2&edit=3'
  );
  assert.equal(normalizedQuery('page=0&address_id=hi', ['page', 'address_id']).size, 0);
});
test('image URLs are restricted to same-origin guarded paths', () => {
  assert.equal(safeMediaPath('/api/v1/media/product-images/5'), '/api/v1/media/product-images/5');
  assert.equal(safeMediaPath('/media/categories/one.jpg'), '/media/categories/one.jpg');
  for (const value of [
    'https://example.com/one.png',
    '//host/media/img',
    'javascript:alert(1)',
    '/media/../private',
    '/media/%2e%2e/secret',
    '/media/a.jpg?token=abc',
    '/api/v1/media/product-images/0',
  ]) {
    assert.equal(safeMediaPath(value), null, value);
  }
});
test('retired migration placeholder is absent and manager routes use real components', async () => {
  const source = await read('src/components/states.tsx');
  assert.doesNotMatch(source, /MigrationPage|Migration preview/);
  assert.match(await read('src/app/manager/login/page.tsx'), /ManagerLoginForm/);
  assert.match(await read('src/app/manager/(workspace)/layout.tsx'), /ManagerShell/);
});

test('customer and manager route fallbacks use the same shared implementation', async () => {
  const shared = await read('src/components/states.tsx');
  for (const [file, component] of [
    ['error', 'SectionError'],
    ['loading', 'SectionLoading'],
    ['not-found', 'SectionNotFound'],
  ]) {
    for (const folder of ['src/app/(customer)', 'src/app/manager/(workspace)']) {
      const route = await read(`${folder}/${file}.tsx`);
      assert.ok(
        includesCode(route, `export { ${component} as default } from '@/components/states'`)
      );
      if (file === 'error') assert.match(route, /^'use client';/);
    }
    assert.ok(includesCode(shared, `export function ${component}(`));
  }
  assert.match(shared, /check its latest\s+status before trying again/);
  assert.doesNotMatch(shared, /No action was submitted/);
});
