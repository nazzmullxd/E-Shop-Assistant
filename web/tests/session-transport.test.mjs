import test from 'node:test';
import assert from 'node:assert/strict';
import { createCustomerSession, ApiError } from '../src/features/auth/customer-session.ts';
import { createManagerSession } from '../src/features/auth/manager-session.ts';
import { createTransport } from '../src/features/auth/session-transport.ts';
import { PERMISSIONS } from '../src/features/workspace/workspace-access.ts';
const ok = data => new Response(JSON.stringify({ data }), { status: 200 });
const denied = () => new Response(JSON.stringify({ error: { code: 'EXPIRED' } }), { status: 401 });
const deferred = () => {
  let resolve;
  const promise = new Promise(r => {
    resolve = r;
  });
  return { promise, resolve };
};
for (const [role, create, loginPath] of [
  ['customer', createCustomerSession, 'customer'],
  ['manager', createManagerSession, 'staff'],
]) {
  const identity = id => ({ id, role, full_name: `Account ${id}`, email: null });
  function setup() {
    const pending = deferred();
    const calls = [];
    let next = 1;
    let refreshId = 1;
    const session = create(async (url, opt) => {
      calls.push({ url, opt });
      if (url.endsWith(`/auth/${loginPath}/login`)) {
        const id = next++;
        return ok({ user: identity(id), access_token: `token-${id}` });
      }
      if (url.endsWith('/auth/refresh')) {
        return refreshId === 0
          ? denied()
          : ok({ user: identity(refreshId), access_token: `token-${refreshId}` });
      }
      if (url.endsWith('/auth/me')) return ok(identity(Number(opt.headers.Authorization.at(-1))));
      if (url.endsWith('/auth/permissions')) {
        return ok({ role, permissions: [PERMISSIONS.catalog] });
      }
      if (url.endsWith('/protected')) return pending.promise;
      throw Error(url);
    });
    return {
      session,
      pending,
      calls,
      setRefresh: id => {
        refreshId = id;
      },
    };
  }
  test(`${role}: delayed 401 cannot replay a write after another login`, async () => {
    const { session, pending, calls } = setup();
    await session.login('account-one', 'password');
    const write = session.request('/protected', { method: 'POST', body: { quantity: 1 } });
    const rejected = assert.rejects(write, { code: 'SESSION_CHANGED' });
    await session.login('account-two', 'password');
    pending.resolve(denied());
    await rejected;
    assert.equal(calls.filter(x => x.url.endsWith('/protected')).length, 1);
    assert.equal(session.snapshot().user.id, 2);
  });
  test(`${role}: refresh to another same-role identity cannot replay a pending write`, async () => {
    const { session, pending, calls, setRefresh } = setup();
    await session.login('account-one', 'password');
    setRefresh(2);
    const write = session.request('/protected', { method: 'POST', body: { quantity: 1 } });
    const rejected = assert.rejects(write, { code: 'SESSION_CHANGED' });
    pending.resolve(denied());
    await rejected;
    assert.equal(calls.filter(x => x.url.endsWith('/protected')).length, 1);
    assert.equal(session.snapshot().user.id, 2);
  });
  test(`${role}: identity loss invalidates a pending write before a different account is restored`, async () => {
    const { session, pending, calls, setRefresh } = setup();
    await session.login('account-one', 'password');
    const write = session.request('/protected', { method: 'POST', body: { quantity: 1 } });
    const rejected = assert.rejects(write, { code: 'SESSION_CHANGED' });
    setRefresh(0);
    assert.equal(await session.refresh(), null);
    setRefresh(2);
    await session.refresh();
    pending.resolve(denied());
    await rejected;
    assert.equal(calls.filter(x => x.url.endsWith('/protected')).length, 1);
    assert.equal(session.snapshot().user.id, 2);
  });
  test(`${role}: malformed verified identity never grants a session`, async () => {
    const session = create(async url =>
      url.endsWith('/auth/refresh')
        ? ok({ user: identity(1), access_token: 'token-1' })
        : url.endsWith('/auth/me')
          ? ok({ ...identity(1), full_name: [] })
          : ok({ role, permissions: [PERMISSIONS.catalog] })
    );
    assert.equal(await session.bootstrap(), null);
    assert.equal(session.snapshot().user, null);
  });
}
test('transport shares ApiError and safely parses malformed error metadata', async () => {
  const raw = createTransport(
    async () =>
      new Response(JSON.stringify({ error: { code: {}, message: [], request_id: 7 } }), {
        status: 422,
        headers: { 'x-request-id': 'trace-1' },
      })
  );
  await assert.rejects(
    raw('/auth/me'),
    e =>
      e instanceof ApiError &&
      e.code === 'HTTP_ERROR' &&
      e.requestId === 'trace-1' &&
      e.status === 422
  );
});
test('transport keeps protected staff media and JSON behavior distinct', async () => {
  const calls = [];
  const raw = createTransport(async (url, opt) => {
    calls.push(opt);
    return new Response('image', { status: 200 });
  }, true);
  const form = new FormData();
  form.append('caption', 'example');
  const blob = await raw('/media', {
    method: 'POST',
    body: form,
    responseType: 'blob',
    accessToken: 'staff-token',
  });
  assert.equal(await blob.text(), 'image');
  assert.equal(calls[0].body, form);
  assert.equal(calls[0].headers['Content-Type'], undefined);
  assert.equal(calls[0].headers.Authorization, 'Bearer staff-token');
  await assert.rejects(raw('//foreign.invalid'), { code: 'NETWORK_ERROR' });
  assert.equal(calls.length, 1);
});
test('staff revalidation cannot overwrite a newer access token', async () => {
  const pending = deferred();
  let meCalls = 0;
  const staff = { id: 1, role: 'manager', full_name: 'Staff', email: null };
  const session = createManagerSession(async (url, opt) => {
    if (url.endsWith('/auth/staff/login')) return ok({ user: staff, access_token: 'old' });
    if (url.endsWith('/auth/refresh')) return ok({ user: staff, access_token: 'new' });
    if (url.endsWith('/auth/me')) return ++meCalls === 2 ? pending.promise : ok(staff);
    if (url.endsWith('/auth/permissions')) {
      return ok({ role: 'manager', permissions: [PERMISSIONS.catalog] });
    }
    if (url.endsWith('/protected')) return ok(opt.headers.Authorization);
    throw Error(url);
  });
  await session.login('staff', 'password');
  const stale = session.revalidate();
  await session.refresh();
  pending.resolve(ok(staff));
  assert.equal(await stale, null);
  assert.deepEqual(await session.request('/protected'), { data: 'Bearer new' });
});
test('late staff logout response cannot overwrite a newer local login', async () => {
  const pending = deferred();
  let next = 1;
  const user = id => ({ id, role: 'manager', full_name: 'Staff', email: null });
  const session = createManagerSession(async (url, opt) => {
    if (url.endsWith('/auth/staff/login')) {
      const id = next++;
      return ok({ user: user(id), access_token: `token-${id}` });
    }
    if (url.endsWith('/auth/me')) return ok(user(Number(opt.headers.Authorization.at(-1))));
    if (url.endsWith('/auth/permissions')) {
      return ok({ role: 'manager', permissions: [PERMISSIONS.catalog] });
    }
    if (url.endsWith('/auth/logout')) return pending.promise;
    throw Error(url);
  });
  await session.login('first', 'password');
  const logout = session.logout();
  await session.login('second', 'password');
  pending.resolve(new Response(null, { status: 204 }));
  await logout;
  assert.equal(session.snapshot().user.id, 2);
});

test('detached customer session request preserves authenticated transport', async () => {
  const user = { id: 1, role: 'customer', full_name: 'Customer', email: null };
  const session = createCustomerSession(async (url, opt) => {
    if (url.endsWith('/auth/customer/login')) return ok({ user, access_token: 'customer-token' });
    if (url.endsWith('/auth/me')) return ok(user);
    return ok({ authorization: opt.headers.Authorization, key: opt.headers['Idempotency-Key'] });
  });
  await session.login('customer@example.test', 'password');
  const request = session.request;
  assert.deepEqual(
    await request('/protected', { method: 'POST', headers: { 'Idempotency-Key': 'test-12345' } }),
    { data: { authorization: 'Bearer customer-token', key: 'test-12345' } }
  );
});
