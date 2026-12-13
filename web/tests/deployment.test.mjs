/** Offline deployment checks; browser and live-release checks run separately. */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { legacyRouteDestination } from '../public/legacy-route-bridge.mjs';

const root = resolve(fileURLToPath(new URL('../..', import.meta.url)));
const read = path => readFileSync(join(root, path), 'utf8');

test('customer static bookmarks resolve to the migrated application, retaining safe queries', () => {
  assert.equal(legacyRouteDestination('/index.html', '#/'), '/');
  assert.equal(
    legacyRouteDestination('/index.html', '#/products?category=rice&page=2'),
    '/products?category=rice&page=2'
  );
  assert.equal(
    legacyRouteDestination('/index.html', '#/products/organic-rice'),
    '/products/organic-rice'
  );
  assert.equal(legacyRouteDestination('/index.html', '#/orders/55'), '/orders/55');
  assert.equal(
    legacyRouteDestination('/index.html', '#/verify-email?token=abc'),
    '/verify-email?token=abc'
  );
  assert.equal(
    legacyRouteDestination('/verify-email/index.html', '', '?token=abc'),
    '/verify-email?token=abc'
  );
});
test('manager static bookmarks resolve to manager routes', () => {
  assert.equal(legacyRouteDestination('/manager.html', '#/'), '/manager');
  assert.equal(
    legacyRouteDestination('/manager.html', '#/orders?status=packed'),
    '/manager/orders?status=packed'
  );
  assert.equal(legacyRouteDestination('/manager.html', '#/products/42'), '/manager/products/42');
  assert.equal(
    legacyRouteDestination('/manager.html', '#/inventory?variant_id=123'),
    '/manager/inventory?variant_id=123'
  );
});

test('verification bookmarks preserve the first token and enforce its length limit', () => {
  const destination = search => legacyRouteDestination('/verify-email/index.html', '', search);
  assert.equal(destination(''), '/verify-email');
  assert.equal(destination('?token='), '/verify-email?token=');
  assert.equal(destination('?token=first&token=second'), '/verify-email?token=first');
  assert.equal(destination('?token=a%2Bb%26c'), '/verify-email?token=a%2Bb%26c');
  assert.equal(
    destination(`?token=${'a'.repeat(1024)}`),
    `/verify-email?token=${'a'.repeat(1024)}`
  );
  assert.equal(destination(`?token=${'a'.repeat(1025)}`), '/verify-email');
});
test('bookmark bridge is allowlisted and never an open redirect', () => {
  for (const bad of [
    '#//evil.example',
    'https://evil.example',
    '#/../bad',
    '#/unknown',
    '#/products/%2Fsecret',
    '#/orders/../manager',
    '#/products/<script>',
    '#/products\\foo',
    '#/orders/-9',
    '#/orders/0',
  ]) {
    assert.equal(legacyRouteDestination('/index.html', bad), '/', bad);
  }
  assert.equal(legacyRouteDestination('/manager.html', '#/customers/me/orders'), '/manager');
  assert.equal(legacyRouteDestination('/wrong.html', '#/products'), null);
  assert.equal(legacyRouteDestination('/index.html', '#/products?evil=1&q=bar'), '/products?q=bar');
});
test('Compose preserves PostgreSQL and persistent media volumes with private services', () => {
  const compose = read('deploy/local/compose.yaml');
  assert.match(compose, /db:\s*\n\s*image: postgres:16-alpine/);
  assert.match(compose, /pgdata:\/var\/lib\/postgresql\/data/);
  assert.match(compose, /media:\/data\/media/);
  assert.match(compose, /API_INTERNAL_ORIGIN: http:\/\/api:8000/);
  assert.match(
    compose,
    /CORS_ORIGINS: \${CORS_ORIGINS:-http:\/\/127\.0\.0\.1:8080,http:\/\/localhost:8080}/
  );
  assert.match(compose, /dockerfile: deploy\/local\/Dockerfile.frontend/);
  assert.match(compose, /dockerfile: deploy\/local\/Dockerfile.gateway/);
  assert.match(compose, /127\.0\.0\.1:\$\{MVP_PORT:-8080\}:8080/);
  assert.doesNotMatch(compose, /(?:POSTGRES_PASSWORD|AUTH_JWT_SECRET_KEY): (?!\$\{)/);
});
test('Next Docker build is lockfile-gated, runs full checks, uses standalone non-root runtime', () => {
  const dockerfile = read('deploy/local/Dockerfile.frontend');
  assert.match(dockerfile, /test -f package-lock\.json/);
  assert.match(dockerfile, /npm ci/);
  assert.match(
    dockerfile,
    /API_INTERNAL_ORIGIN=http:\/\/api:8000/,
    'rewrites must target container DNS at Next build time'
  );
  assert.match(dockerfile, /npm run lint && npm run typecheck && npm run build/);
  assert.match(dockerfile, /\.next\/standalone/);
  assert.match(dockerfile, /USER nextjs/);
  assert.doesNotMatch(dockerfile, /npm (?:install|i) --/);
  assert.doesNotMatch(
    dockerfile,
    /COPY \. \./,
    'avoid copying legacy credentials into builder images'
  );
});
test('gateway retains cookies, same-origin proxy, the maintained bookmark bridge', () => {
  const gateway = read('deploy/local/nginx.next.conf');
  assert.match(gateway, /location \/api\/\s*\{/);
  assert.match(gateway, /proxy_pass http:\/\/api:8000/);
  assert.match(gateway, /proxy_pass http:\/\/frontend:3000/);
  assert.match(gateway, /location = \/index\.html/);
  assert.match(gateway, /location = \/manager\.html/);
  assert.doesNotMatch(gateway, /proxy_cookie_(?:domain|path)/);
});
test('active frontend container has no archived-source build dependency', () => {
  const frontendDocker = read('deploy/local/Dockerfile.frontend');
  assert.doesNotMatch(frontendDocker, /legacy_archive|source\.zip|frontend-legacy/);
  assert.match(read('web/next.config.ts'), /output: 'standalone'/);
  assert.ok(existsSync(join(root, 'scripts/release/smoke_next.py')));
});
