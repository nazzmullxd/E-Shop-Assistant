import test from 'node:test';
import assert from 'node:assert/strict';
import { resolveApiOrigin, apiRewrite } from '../api-origin.ts';

test('development upstream defaults to private loopback port 8000', () => {
  assert.equal(resolveApiOrigin({}), 'http://127.0.0.1:8000');
});

test('production Docker hostname remains server-only', () => {
  assert.equal(resolveApiOrigin({ API_INTERNAL_ORIGIN: 'http://api:8000' }), 'http://api:8000');
});

test('HTTPS origins with explicit port are supported', () => {
  assert.equal(
    resolveApiOrigin({ API_INTERNAL_ORIGIN: 'https://backend.example.test:8443' }),
    'https://backend.example.test:8443'
  );
});

for (const invalid of [
  'javascript:alert(1)',
  'file:///etc/passwd',
  '//untrusted.test',
  'http://api:8000/api/v1',
  'http://api:8000?foo=bar',
  'http://user:secret@api:8000',
  'http://api:8000/#fragment',
  'http://api:8000/',
  'https://api.test/path',
]) {
  test(`invalid configured origin rejected: ${invalid}`, () => {
    assert.throws(() => resolveApiOrigin({ API_INTERNAL_ORIGIN: invalid }), /API_INTERNAL_ORIGIN/);
  });
}

test('rewrite preserves the full /api/v1 prefix and relative path', () => {
  assert.deepEqual(apiRewrite('http://api:8000'), {
    source: '/api/v1/:path*',
    destination: 'http://api:8000/api/v1/:path*',
  });
});

test('empty configuration defaults and surrounding whitespace is normalized', () => {
  assert.equal(resolveApiOrigin({ API_INTERNAL_ORIGIN: '  ' }), 'http://127.0.0.1:8000');
  assert.equal(resolveApiOrigin({ API_INTERNAL_ORIGIN: ' http://api:8000 ' }), 'http://api:8000');
});

test('Vercel requires explicit configuration; local production retains Docker DNS', () => {
  assert.throws(() => resolveApiOrigin({ VERCEL: '1' }), /required/);
  assert.throws(() => resolveApiOrigin({ VERCEL: '1', API_INTERNAL_ORIGIN: ' ' }), /required/);
  assert.equal(
    resolveApiOrigin({ NODE_ENV: 'production', API_INTERNAL_ORIGIN: 'http://api:8000' }),
    'http://api:8000'
  );
  assert.equal(
    resolveApiOrigin({ VERCEL: '1', API_INTERNAL_ORIGIN: 'https://api.example.com' }),
    'https://api.example.com'
  );
});

for (const origin of [
  'http://api.example.com',
  'https://localhost',
  'https://api:8000',
  'https://127.0.0.1',
  'https://10.0.0.8',
  'https://169.254.169.254',
  'https://[::1]',
  'https://[::ffff:7f00:1]',
  'https://api.internal',
  'https://api.local',
  'https://test.localhost',
  'https://api.localdomain',
  'https://api.example.com.',
  'https://2130706433',
  'https://0x7f000001',
  'https://bad_host.example.com',
  'https://-bad.example.com',
  'https://api.test',
  'https://api.invalid',
]) {
  test(`hosted origin refuses unreachable/private target ${origin}`, () => {
    assert.throws(
      () => resolveApiOrigin({ VERCEL: '1', API_INTERNAL_ORIGIN: origin }),
      /API_INTERNAL_ORIGIN/
    );
  });
}

for (const key of [
  'VERCEL_URL',
  'VERCEL_BRANCH_URL',
  'VERCEL_PROJECT_PRODUCTION_URL',
  'APP_PUBLIC_ORIGIN',
]) {
  test(`hosted origin cannot proxy back to frontend via ${key}`, () => {
    assert.throws(
      () =>
        resolveApiOrigin({
          VERCEL: '1',
          API_INTERNAL_ORIGIN: 'https://shop.example.com',
          [key]: key === 'APP_PUBLIC_ORIGIN' ? 'https://shop.example.com' : 'shop.example.com',
        }),
      /frontend/
    );
  });
}

test('backend-free preview is explicit and prohibited in production and local mode', () => {
  assert.equal(
    resolveApiOrigin({ VERCEL: '1', VERCEL_ENV: 'preview', SMARTSTOCK_PREVIEW_ONLY: '1' }),
    null
  );
  for (const env of [
    {},
    { VERCEL: '1', VERCEL_ENV: 'production' },
    { VERCEL: '1', VERCEL_ENV: 'development' },
    { VERCEL: '1', VERCEL_ENV: 'preview', API_INTERNAL_ORIGIN: 'https://api.example.com' },
  ]) {
    assert.throws(
      () => resolveApiOrigin({ ...env, SMARTSTOCK_PREVIEW_ONLY: '1' }),
      /SMARTSTOCK_PREVIEW_ONLY/
    );
  }
});

test('explicit frontend-only publication supports production without inventing an API origin', () => {
  for (const VERCEL_ENV of ['preview', 'production']) {
    assert.equal(
      resolveApiOrigin({ VERCEL: '1', VERCEL_ENV, SMARTSTOCK_FRONTEND_ONLY: '1' }),
      null
    );
  }
  for (const env of [
    {},
    { VERCEL: '1', VERCEL_ENV: 'development' },
    { VERCEL: '1', VERCEL_ENV: 'production', API_INTERNAL_ORIGIN: 'https://api.example.com' },
    { VERCEL: '1', VERCEL_ENV: 'preview', SMARTSTOCK_PREVIEW_ONLY: '1' },
  ]) {
    assert.throws(
      () => resolveApiOrigin({ ...env, SMARTSTOCK_FRONTEND_ONLY: '1' }),
      /SMARTSTOCK_FRONTEND_ONLY/
    );
  }
  assert.throws(
    () => resolveApiOrigin({ VERCEL: '1', VERCEL_ENV: 'production' }),
    /API_INTERNAL_ORIGIN/
  );
});
