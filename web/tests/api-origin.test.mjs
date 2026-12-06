import test from 'node:test';
import assert from 'node:assert/strict';
import { resolveApiOrigin, apiRewrite } from '../config/api-origin.ts';

test('development upstream defaults to private loopback port 8000', () => {
  assert.equal(resolveApiOrigin({}), 'http://127.0.0.1:8000');
});

test('production Docker hostname remains server-only', () => {
  assert.equal(resolveApiOrigin({ API_INTERNAL_ORIGIN: 'http://api:8000' }), 'http://api:8000');
});

test('HTTPS origins with explicit port are supported', () => {
  assert.equal(resolveApiOrigin({ API_INTERNAL_ORIGIN: 'https://backend.example.test:8443' }),
    'https://backend.example.test:8443');
});

for (const invalid of [
  'javascript:alert(1)', 'file:///etc/passwd', '//untrusted.test',
  'http://api:8000/api/v1', 'http://api:8000?foo=bar',
  'http://user:secret@api:8000', 'http://api:8000/#fragment',
  'http://api:8000/', 'https://api.test/path',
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
