import { includesCode } from './code.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { resolve, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createCustomerSession, ApiError } from '../src/features/auth/customer-session.ts';
import { safeCustomerReturnTo, customerLoginHref } from '../src/features/auth/safe-return.ts';
const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '..');
const customer = {
  id: 7,
  full_name: 'Customer Test',
  email: 'customer@example.invalid',
  role: 'customer',
};
const staff = { ...customer, id: 8, role: 'manager' };
const apiResponse = (status, body) => ({
  ok: status >= 200 && status < 300,
  status,
  headers: { get: () => null },
  text: async () => (status === 204 ? '' : JSON.stringify(body)),
});
const success = data => apiResponse(200, { data });
const credentials = (access_token = 'token-one', user = customer) => ({
  access_token,
  user,
  token_type: 'bearer',
  expires_in: 900,
});
const denied = () =>
  apiResponse(401, { error: { code: 'INVALID_REFRESH_TOKEN', message: 'Invalid session' } });
function backend(route, log) {
  return async (url, options) => {
    log.push({ url, options });
    return route(url, options);
  };
}

test('restore uses same-origin cookie refresh, verifies backend identity, keeps bearer private', async () => {
  const calls = [];
  const service = createCustomerSession(
    backend(url => {
      if (url === '/api/v1/auth/refresh') return success(credentials());
      if (url === '/api/v1/auth/me') return success(customer);
      if (url === '/api/v1/customers/me/cart') return success({ items: [] });
      throw Error('unexpected URL ' + url);
    }, calls)
  );
  assert.deepEqual(service.snapshot(), { status: 'checking', user: null });
  await service.bootstrap();
  assert.equal(service.snapshot().status, 'authenticated');
  assert.deepEqual(service.snapshot().user, customer);
  assert.equal('access_token' in service.snapshot(), false);
  assert.deepEqual(await service.request('/customers/me/cart'), { data: { items: [] } });
  assert.deepEqual(
    calls.map(x => x.url),
    ['/api/v1/auth/refresh', '/api/v1/auth/me', '/api/v1/customers/me/cart']
  );
  assert.equal(calls[0].options.credentials, 'include');
  assert.equal(calls[0].options.cache, 'no-store');
  assert.equal('Authorization' in calls[0].options.headers, false);
  assert.equal(calls[1].options.headers.Authorization, 'Bearer token-one');
  assert.equal(calls[2].options.headers.Authorization, 'Bearer token-one');
});

test('missing refresh cookie yields guest and prevents protected fetch', async () => {
  const calls = [];
  const service = createCustomerSession(backend(() => denied(), calls));
  assert.equal(await service.bootstrap(), null);
  assert.deepEqual(service.snapshot(), { status: 'guest', user: null });
  await assert.rejects(service.request('/customers/me/orders'), e => e.code === 'AUTH_REQUIRED');
  assert.ok(calls.every(x => x.url === '/api/v1/auth/refresh'));
});

test('customer login sends only email/password and checks /auth/me; private GET is bearer protected', async () => {
  const calls = [];
  const service = createCustomerSession(
    backend(url => {
      if (url === '/api/v1/auth/customer/login') return success(credentials());
      if (url === '/api/v1/auth/me') return success(customer);
      if (url === '/api/v1/customers/me/orders') return success({ items: [] });
      throw Error('unexpected ' + url);
    }, calls)
  );
  assert.deepEqual(await service.login('customer@example.invalid', 'unit-password'), customer);
  assert.equal(calls[0].options.method, 'POST');
  assert.deepEqual(JSON.parse(calls[0].options.body), {
    email: 'customer@example.invalid',
    password: 'unit-password',
  });
  assert.equal('Authorization' in calls[0].options.headers, false);
  await service.request('/customers/me/orders');
  assert.equal(calls.at(-1).options.headers.Authorization, 'Bearer token-one');
});

test('staff identity is rejected during refresh; no customer bearer is granted', async () => {
  const calls = [];
  const service = createCustomerSession(
    backend(url => {
      if (url === '/api/v1/auth/refresh') return success(credentials('stafftoken', staff));
      throw Error('unexpected ' + url);
    }, calls)
  );
  assert.equal(await service.bootstrap(), null);
  assert.equal(service.snapshot().status, 'wrong_role');
  assert.equal(service.snapshot().user, null);
  assert.ok(calls.every(x => !x.options.headers.Authorization));
});

test('staff identity rejected even if identity endpoint contradicts customer login response', async () => {
  const service = createCustomerSession(async url =>
    url === '/api/v1/auth/customer/login' ? success(credentials()) : success(staff)
  );
  await assert.rejects(
    service.login('customer@example.invalid', 'password'),
    e => e.code === 'CUSTOMER_ONLY'
  );
  assert.equal(service.snapshot().status, 'guest');
});

test('401 refresh/retry is once only and uses new bearer', async () => {
  let requests = 0;
  let rotations = 0;
  const log = [];
  const service = createCustomerSession(
    backend((url, opt) => {
      if (url === '/api/v1/auth/customer/login') return success(credentials());
      if (url === '/api/v1/auth/me') return success(customer);
      if (url === '/api/v1/auth/refresh') {
        rotations++;
        return success(credentials('token-two'));
      }
      if (url === '/api/v1/customers/me/cart') {
        requests++;
        return opt.headers.Authorization === 'Bearer token-one' ? denied() : success({ total: 10 });
      }
      throw Error('unexpected ' + url);
    }, log)
  );
  await service.login('customer@example.invalid', 'pass');
  assert.deepEqual(await service.request('/customers/me/cart'), { data: { total: 10 } });
  assert.equal(requests, 2);
  assert.equal(rotations, 1);
  assert.deepEqual(
    log
      .filter(x => x.url === '/api/v1/customers/me/cart')
      .map(x => x.options.headers.Authorization),
    ['Bearer token-one', 'Bearer token-two']
  );
});

test('repeated 401 does not loop and clears invalid local session', async () => {
  let rotations = 0;
  let attempts = 0;
  const service = createCustomerSession(async url => {
    if (url === '/api/v1/auth/customer/login') return success(credentials());
    if (url === '/api/v1/auth/me') return success(customer);
    if (url === '/api/v1/auth/refresh') {
      rotations++;
      return success(credentials('token-two'));
    }
    if (url === '/api/v1/customers/me/cart') {
      attempts++;
      return denied();
    }
    throw Error(url);
  });
  await service.login('customer@example.invalid', 'pass');
  await assert.rejects(service.request('/customers/me/cart'), e => e.status === 401);
  assert.equal(rotations, 1);
  assert.equal(attempts, 2);
  assert.equal(service.snapshot().status, 'guest');
});

test('simultaneous expired requests share one rotating refresh call', async () => {
  let rotations = 0;
  const service = createCustomerSession(async (url, opt) => {
    if (url === '/api/v1/auth/customer/login') return success(credentials());
    if (url === '/api/v1/auth/me') return success(customer);
    if (url === '/api/v1/auth/refresh') {
      rotations++;
      await new Promise(r => setTimeout(r, 10));
      return success(credentials('token-two'));
    }
    if (url === '/api/v1/customers/me/cart') {
      return opt.headers.Authorization === 'Bearer token-one' ? denied() : success({ ok: true });
    }
    throw Error(url);
  });
  await service.login('customer@example.invalid', 'pass');
  await Promise.all([service.request('/customers/me/cart'), service.request('/customers/me/cart')]);
  assert.equal(rotations, 1);
});

test('API outage is distinct from invalid session and retry may restore', async () => {
  let offline = true;
  const service = createCustomerSession(async url => {
    if (offline) throw Error('no network');
    if (url === '/api/v1/auth/refresh') return success(credentials());
    return success(customer);
  });
  await assert.rejects(
    service.bootstrap(),
    e => e instanceof ApiError && e.code === 'NETWORK_ERROR'
  );
  assert.equal(service.snapshot().status, 'unavailable');
  offline = false;
  await service.bootstrap();
  assert.equal(service.snapshot().status, 'authenticated');
});

test('logout revokes through backend and clears memory; failed revocation is surfaced', async () => {
  let failLogout = false;
  const calls = [];
  const service = createCustomerSession(
    backend(url => {
      if (url === '/api/v1/auth/customer/login') return success(credentials());
      if (url === '/api/v1/auth/me') return success(customer);
      if (url === '/api/v1/auth/logout') {
        return failLogout
          ? apiResponse(503, { error: { message: 'Unavailable' } })
          : apiResponse(204, null);
      }
      throw Error(url);
    }, calls)
  );
  await service.login('customer@example.invalid', 'pass');
  await service.logout();
  assert.equal(service.snapshot().status, 'guest');
  assert.equal(calls.at(-1).options.credentials, 'include');
  await service.login('customer@example.invalid', 'pass');
  failLogout = true;
  await assert.rejects(service.logout(), e => e.status === 503);
  assert.equal(service.snapshot().user, null);
});

test('logout wins if an in-flight refresh resolves later', async () => {
  let complete;
  const service = createCustomerSession(async url => {
    if (url === '/api/v1/auth/refresh') {
      return new Promise(resolve => {
        complete = resolve;
      });
    }
    if (url === '/api/v1/auth/logout') return apiResponse(204, null);
    if (url === '/api/v1/auth/me') return success(customer);
    throw Error(url);
  });
  const boot = service.bootstrap();
  await Promise.resolve();
  await service.logout();
  complete(success(credentials()));
  await boot;
  assert.equal(service.snapshot().status, 'guest');
});

test('safe return routes reject offsite, encoded traversal, secrets, arbitrary query', () => {
  for (const candidate of [
    'https://evil.example',
    '//evil.example',
    '/\\evil',
    '/manager',
    '/%2e%2e/cart',
    '/cart#token',
    '/auth/logout',
    '/orders/me',
  ]) {
    assert.equal(safeCustomerReturnTo(candidate), '/', candidate);
  }
  assert.equal(
    safeCustomerReturnTo('/checkout?address_id=7&access_token=secret'),
    '/checkout?address_id=7'
  );
  assert.equal(
    safeCustomerReturnTo('/assistant?conversation_id=3&role=admin'),
    '/assistant?conversation_id=3'
  );
  assert.equal(safeCustomerReturnTo('/orders/12'), '/orders/12');
  assert.equal(customerLoginHref('/orders/12'), '/login?next=%2Forders%2F12');
});

test('all protected screens use guard; auth pages use real forms; no browser token persistence', async () => {
  const read = async path => readFile(join(root, path), 'utf8');
  assert.match(await read('src/app/(customer)/(protected)/layout.tsx'), /CustomerGuard/);
  for (const [page, component] of [
    ['login', 'LoginForm'],
    ['register', 'RegisterForm'],
    ['verify-email', 'VerificationForm'],
  ]) {
    assert.match(await read(`src/app/(customer)/${page}/page.tsx`), new RegExp(component));
  }
  const core = await read('src/features/auth/customer-session.ts');
  assert.doesNotMatch(core, /localStorage|sessionStorage|indexedDB|document\.cookie/i);
  const transport = await read('src/features/auth/session-transport.ts');
  assert.doesNotMatch(transport, /localStorage|sessionStorage|indexedDB|document\.cookie/i);
  assert.match(transport, /credentials:\s*['"]include['"]/);
  assert.match(transport, /cache:\s*['"]no-store['"]/);
  const backend = await readFile(join(root, '../backend/app/api/authentication.py'), 'utf8');
  for (const route of [
    '/customer/register',
    '/email/verify',
    '/email/resend-verification',
    '/customer/login',
    '/refresh',
    '/me',
    '/logout',
  ]) {
    assert.ok(includesCode(backend, '"' + route + '"'), route);
  }
});

test('registration, verification and resend use exact public API contracts without bearer', async () => {
  const calls = [];
  const service = createCustomerSession(
    backend(url => {
      if (url === '/api/v1/auth/customer/register') {
        return apiResponse(202, { data: { message: 'Check email' } });
      }
      if (url === '/api/v1/auth/email/verify') return success({ message: 'Verified' });
      if (url === '/api/v1/auth/email/resend-verification') {
        return apiResponse(202, { data: { message: 'Check email' } });
      }
      throw Error(url);
    }, calls)
  );
  await service.request('/auth/customer/register', {
    auth: false,
    method: 'POST',
    body: {
      full_name: 'Example Test',
      email: 'person@example.invalid',
      phone: null,
      password: 'long-example-password',
    },
  });
  await service.request('/auth/email/verify', {
    auth: false,
    method: 'POST',
    body: { token: 'some-one-time-verification-token' },
  });
  await service.request('/auth/email/resend-verification', {
    auth: false,
    method: 'POST',
    body: { email: 'person@example.invalid' },
  });
  assert.deepEqual(
    calls.map(x => x.url),
    [
      '/api/v1/auth/customer/register',
      '/api/v1/auth/email/verify',
      '/api/v1/auth/email/resend-verification',
    ]
  );
  assert.ok(
    calls.every(x => x.options.credentials === 'include' && !('Authorization' in x.options.headers))
  );
  assert.deepEqual(JSON.parse(calls[0].options.body), {
    full_name: 'Example Test',
    email: 'person@example.invalid',
    phone: null,
    password: 'long-example-password',
  });
  assert.deepEqual(JSON.parse(calls[1].options.body), {
    token: 'some-one-time-verification-token',
  });
});

test('an old private response cannot be committed after logout', async () => {
  let resolveCart;
  const service = createCustomerSession(async url => {
    if (url === '/api/v1/auth/customer/login') return success(credentials());
    if (url === '/api/v1/auth/me') return success(customer);
    if (url === '/api/v1/auth/logout') return apiResponse(204, null);
    if (url === '/api/v1/customers/me/cart') {
      return new Promise(resolve => {
        resolveCart = resolve;
      });
    }
    throw Error(url);
  });
  await service.login('customer@example.invalid', 'pass');
  const reading = service.request('/customers/me/cart');
  await service.logout();
  resolveCart(success({ secret: 'stale private data' }));
  await assert.rejects(reading, e => e.code === 'SESSION_CHANGED');
  assert.equal(service.snapshot().status, 'guest');
});
