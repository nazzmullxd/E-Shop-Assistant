import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createCatalogClient } from '../src/features/catalog/catalog-client.ts';
import { serviceUnavailable } from '../src/lib/service-unavailable.ts';
import { GET as verificationRedirect } from '../src/app/verify-email/index.html/route.ts';

test('verification redirect keeps query and privacy headers on a same-origin relative target', () => {
  const response = verificationRedirect(
    new Request(
      'https://shop.example.com/verify-email/index.html?token=read-only&next=https://outside.example'
    )
  );
  assert.equal(response.status, 302);
  assert.equal(
    response.headers.get('location'),
    '/verify-email?token=read-only&next=https://outside.example'
  );
  assert.equal(response.headers.get('referrer-policy'), 'no-referrer');
  assert.equal(response.headers.get('cache-control'), 'private, no-store');
  assert.equal(response.headers.get('x-content-type-options'), 'nosniff');
});

test('backend-free preview returns unavailable instead of empty or synthetic catalog data', async () => {
  const client = createCatalogClient(() => {
    throw new Error('Preview must not issue network requests');
  }, null);
  for (const request of [
    () => client.categories(),
    () => client.products(),
    () => client.product('rice'),
  ]) {
    await assert.rejects(
      request(),
      error => error.status === 503 && /unavailable/.test(error.message)
    );
  }
  const response = serviceUnavailable();
  assert.equal(response.status, 503);
  assert.equal(response.headers.get('cache-control'), 'private, no-store');
  assert.equal((await response.json()).error.code, 'SERVICE_UNAVAILABLE');
});

test('bookmark assets are maintained directly in the served public directory', async () => {
  const html = await readFile(new URL('../public/_compat/bridge.html', import.meta.url), 'utf8');
  const script = await readFile(
    new URL('../public/legacy-route-bridge.mjs', import.meta.url),
    'utf8'
  );
  assert.match(html, /legacy-route-bridge\.mjs/);
  assert.match(script, /legacyRouteDestination/);
});
