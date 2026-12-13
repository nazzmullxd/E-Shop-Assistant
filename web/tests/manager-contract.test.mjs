import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { resolve, dirname, join } from 'node:path';
import { createManagerSession } from '../src/features/auth/manager-session.ts';
import {
  canManage,
  isManagerRole,
  PERMISSIONS,
  MANAGER_LINKS,
  requiredManagerPermission,
  safeManagerReturnTo,
  managerLoginHref,
} from '../src/features/workspace/workspace-access.ts';
import { DASHBOARD_METRICS, metricTotal } from '../src/features/workspace/dashboard.ts';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const read = async name => readFile(join(root, name), 'utf8');
const manager = { id: 34, full_name: 'Staff Tester', username: 'testmanager', role: 'manager' };
const admin = { ...manager, id: 35, role: 'super_admin' };
const customer = { ...manager, id: 36, role: 'customer' };
const limited = { ...manager, id: 37, role: 'inventory' };
const rights = [
  PERMISSIONS.catalog,
  PERMISSIONS.orders,
  PERMISSIONS.inventory,
  PERMISSIONS.delivery,
];
const response = (status, body) => ({
  ok: status >= 200 && status < 300,
  status,
  headers: { get: () => null },
  text: async () => (status === 204 ? '' : JSON.stringify(body)),
});
const ok = data => response(200, { data });
const denied = () => response(401, { error: { code: 'NOT_AUTHORIZED', message: 'Expired' } });
const token = (user = manager, access_token = 'access-one') => ({ access_token, user });
function fakeBackend({
  role = manager,
  permissions = rights,
  expireOnce = false,
  failPermissions = false,
} = {}) {
  const log = [];
  let refreshes = 0;
  let protectedCount = 0;
  const fetchImpl = async (url, opt) => {
    log.push({ url, opt });
    if (url === '/api/v1/auth/refresh') {
      refreshes++;
      return ok(token(role, 'fresh-' + refreshes));
    }
    if (url === '/api/v1/auth/staff/login') return ok(token(role));
    if (url === '/api/v1/auth/me') return ok(role);
    if (url === '/api/v1/auth/permissions') {
      return failPermissions
        ? response(403, { error: { code: 'FORBIDDEN' } })
        : ok({ role: role.role, permissions });
    }
    if (url === '/api/v1/auth/logout') return response(204);
    if (url === '/api/v1/admin/orders?page=1&page_size=1') {
      protectedCount++;
      if (expireOnce && protectedCount === 1) return denied();
      return ok({ pagination: { total_items: 6 }, data: [] });
    }
    throw Error('Unexpected URL ' + url);
  };
  return { log, fetchImpl, refreshes: () => refreshes };
}

test('staff refresh reads actual identity and permissions; token never exposed in snapshot', async () => {
  const api = fakeBackend();
  const session = createManagerSession(api.fetchImpl);
  assert.deepEqual(session.snapshot(), { user: null, permissions: [], status: 'checking' });
  assert.deepEqual(await session.bootstrap(), manager);
  assert.equal(session.snapshot().status, 'authenticated');
  assert.deepEqual(session.snapshot().permissions, rights);
  assert.equal('access_token' in session.snapshot(), false);
  assert.deepEqual(
    api.log.map(x => x.url),
    ['/api/v1/auth/refresh', '/api/v1/auth/me', '/api/v1/auth/permissions']
  );
  assert.equal(api.log[0].opt.credentials, 'include');
  assert.equal(api.log[0].opt.cache, 'no-store');
  assert.equal('Authorization' in api.log[0].opt.headers, false);
  assert.equal(api.log[1].opt.headers.Authorization, 'Bearer fresh-1');
});
test('staff login uses username/password and validates role/permission against server', async () => {
  const api = fakeBackend({ role: admin });
  const session = createManagerSession(api.fetchImpl);
  await session.login('  testadmin  ', 'a-private-password');
  assert.deepEqual(JSON.parse(api.log[0].opt.body), {
    username: 'testadmin',
    password: 'a-private-password',
  });
  assert.equal(api.log[0].opt.method, 'POST');
  assert.equal('Authorization' in api.log[0].opt.headers, false);
  assert.equal(session.snapshot().user.role, 'super_admin');
});
test('customer and unknown roles are denied staff session on refresh and login', async () => {
  for (const role of [customer, { ...limited, role: 'unknown' }]) {
    const api = fakeBackend({ role });
    const session = createManagerSession(api.fetchImpl);
    assert.equal(await session.bootstrap(), null);
    assert.equal(session.snapshot().status, 'wrong_role');
    await assert.rejects(session.login('other', 'password'), { code: 'MANAGER_ONLY' });
    assert.equal(session.snapshot().status, 'wrong_role');
    assert.equal(session.snapshot().user, null);
  }
});
test('missing workspace permission denies entry, including for manager role', async () => {
  const api = fakeBackend({ permissions: [PERMISSIONS.orders] });
  const session = createManagerSession(api.fetchImpl);
  assert.equal(await session.bootstrap(), null);
  assert.equal(session.snapshot().status, 'forbidden');
  assert.deepEqual(session.snapshot().permissions, []);
});
test('invalid/missing cookie is guest, not authorized', async () => {
  const session = createManagerSession(async () => denied());
  assert.equal(await session.bootstrap(), null);
  assert.equal(session.snapshot().status, 'guest');
});
test('401 causes only one cookie refresh then retries the original request', async () => {
  const api = fakeBackend({ expireOnce: true });
  const session = createManagerSession(api.fetchImpl);
  await session.login('testmanager', 'pass');
  const result = await session.request('/admin/orders?page=1&page_size=1');
  assert.equal(result.data.pagination.total_items, 6);
  assert.equal(api.refreshes(), 1);
  const orderCalls = api.log.filter(x => x.url.includes('/admin/orders'));
  assert.equal(orderCalls.length, 2);
  assert.equal(orderCalls[0].opt.headers.Authorization, 'Bearer access-one');
  assert.equal(orderCalls[1].opt.headers.Authorization, 'Bearer fresh-1');
});
test('login mutation cannot be overwritten by stale in-flight cookie refresh', async () => {
  let release;
  const api = fakeBackend();
  const session = createManagerSession((url, opt) => {
    if (url === '/api/v1/auth/refresh') {
      return new Promise(r => {
        release = () => r(ok(token(customer)));
      });
    }
    return api.fetchImpl(url, opt);
  });
  const refreshing = session.bootstrap();
  await Promise.resolve();
  await session.login('testmanager', 'pass');
  release();
  assert.equal(await refreshing, null);
  assert.equal(session.snapshot().user.role, 'manager');
});

test('route permission revalidation restores an expired access token from HttpOnly refresh cookie', async () => {
  let meCalls = 0;
  let refreshes = 0;
  const api = fakeBackend();
  const session = createManagerSession((url, opt) => {
    if (url === '/api/v1/auth/me') {
      meCalls++;
      if (meCalls === 2) return Promise.resolve(denied());
    }
    if (url === '/api/v1/auth/refresh') refreshes++;
    return api.fetchImpl(url, opt);
  });
  await session.login('testmanager', 'pass');
  await session.revalidate();
  assert.equal(session.snapshot().status, 'authenticated');
  assert.equal(refreshes, 1);
});
test('new permissions are rechecked and revoked workspace permission fails closed', async () => {
  let rightsNow = rights;
  const api = fakeBackend();
  const session = createManagerSession((url, opt) =>
    url === '/api/v1/auth/permissions'
      ? Promise.resolve(ok({ role: 'manager', permissions: rightsNow }))
      : api.fetchImpl(url, opt)
  );
  await session.login('testmanager', 'pass');
  rightsNow = [PERMISSIONS.orders];
  await assert.rejects(session.revalidate(), { code: 'MANAGER_FORBIDDEN' });
  assert.equal(session.snapshot().status, 'forbidden');
});
test('logout revokes by API and clears local identity even without persistent token storage', async () => {
  const api = fakeBackend();
  const session = createManagerSession(api.fetchImpl);
  await session.login('testmanager', 'pass');
  await session.logout();
  assert.equal(session.snapshot().status, 'guest');
  assert.equal(api.log.at(-1).url, '/api/v1/auth/logout');
  assert.equal(api.log.at(-1).opt.method, 'POST');
});
test('failed logout marks uncertain backend revocation, not confirmed guest', async () => {
  const api = fakeBackend();
  const session = createManagerSession((url, opt) =>
    url === '/api/v1/auth/logout' ? Promise.reject(Error('offline')) : api.fetchImpl(url, opt)
  );
  await session.login('testmanager', 'pass');
  await assert.rejects(session.logout(), { code: 'NETWORK_ERROR' });
  assert.deepEqual(session.snapshot(), { status: 'unavailable', user: null, permissions: [] });
});
test('staff role and real effective permissions determine links and per-page guards', () => {
  assert.equal(isManagerRole('customer'), false);
  assert.equal(isManagerRole('manager'), true);
  assert.equal(canManage(manager, [PERMISSIONS.catalog], PERMISSIONS.inventory), false);
  assert.equal(canManage(customer, rights), false);
  assert.deepEqual(
    MANAGER_LINKS.filter(x => canManage(manager, [PERMISSIONS.catalog], x.permission)).map(
      x => x.label
    ),
    ['Dashboard', 'Categories', 'Products', 'Account security']
  );
  assert.equal(requiredManagerPermission('/manager/orders/7'), PERMISSIONS.orders);
  assert.equal(requiredManagerPermission('/manager/products/4'), PERMISSIONS.catalog);
  assert.equal(requiredManagerPermission('/manager/delivery'), PERMISSIONS.delivery);
});
test('return-to URLs drop query/fragment and reject external redirects and non-manager paths', () => {
  assert.equal(safeManagerReturnTo('/manager/orders?token=secret#frag'), '/manager/orders');
  assert.equal(managerLoginHref('/manager/orders'), '/manager/login?next=%2Fmanager%2Forders');
  for (const s of [
    '//bad.com/manager',
    'https://bad.com/manager',
    '/manager/login',
    '/manager-out',
    '/manager/unknown',
    '/manager/%2fsecret',
    '/manager/orders\\other',
  ]) {
    assert.equal(safeManagerReturnTo(s), '/manager', s);
  }
});
test('dashboard counts only come from valid backend pagination; errors are unavailable', () => {
  assert.equal(DASHBOARD_METRICS.length, 4);
  assert.equal(metricTotal({ pagination: { total_items: 0 } }), 0);
  assert.equal(metricTotal({ pagination: { total_items: 49 } }), 49);
  for (const value of [null, '5', -1, 1.2, Infinity]) {
    assert.equal(metricTotal({ pagination: { total_items: value } }), null);
  }
  assert.equal(metricTotal({ data: [] }), null);
});
test('manager pages are protected by auth provider and role-aware shell with no hardcoded counts', async () => {
  const shell = await read('src/features/workspace/manager-shell.tsx');
  const layout = await read('src/app/manager/layout.tsx');
  const dash = await read('src/features/workspace/manager-dashboard.tsx');
  const login = await read('src/features/auth/manager-login-form.tsx');
  assert.match(layout, /ManagerAuthProvider/);
  assert.match(shell, /requiredManagerPermission/);
  assert.match(shell, /managerLoginHref/);
  assert.match(shell, /aria-current=/);
  assert.match(shell, /MANAGER_LINKS\.filter/);
  assert.match(dash, /session\.request\(metric\.path\)/);
  assert.match(dash, /metricTotal/);
  assert.match(login, /session\.login\(username,\s*password\)/);
  assert.doesNotMatch(dash, /total:\s*(?:\d+|100)/);
});
