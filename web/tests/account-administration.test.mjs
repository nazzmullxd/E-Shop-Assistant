import { includesCode } from './code.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import {
  createAccountClient,
  createSessionClient,
} from '../src/features/account/account-client.ts';
import { createTeamClient, createAuthEventsClient } from '../src/features/staff/team-client.ts';
import { createManagementAgentClient } from '../src/features/assistant/management-client.ts';
import { createTransport } from '../src/features/auth/session-transport.ts';
import { createManagerSession } from '../src/features/auth/manager-session.ts';
import {
  MANAGER_LINKS,
  canManage,
  requiredManagerPermission,
} from '../src/features/workspace/workspace-access.ts';
import { safeCustomerReturnTo } from '../src/features/auth/safe-return.ts';

const stamp = '2026-12-06T10:00:00Z';
const profile = {
  id: 11,
  full_name: 'Customer',
  email: 'customer@example.com',
  phone: null,
  email_verified_at: stamp,
  phone_verified_at: null,
  created_at: stamp,
  updated_at: stamp,
};
const member = {
  id: 44,
  full_name: 'Staff Member',
  username: 'staff.member',
  email: 'staff@example.com',
  phone: null,
  role: 'support',
  is_active: false,
  email_verified_at: null,
  created_at: stamp,
  updated_at: stamp,
};
const sessionRow = {
  id: 1,
  created_at: stamp,
  last_used_at: stamp,
  expires_at: stamp,
  revoked_at: null,
  status: 'active',
  is_current: true,
  browser: 'Edge',
  platform: 'Windows',
  device_type: 'desktop',
  ip_address_masked: '127.0.x.x',
};
function page(items, size = 20) {
  return {
    data: {
      items,
      pagination: {
        page: 1,
        page_size: size,
        total_items: items.length,
        total_pages: items.length ? 1 : 0,
        has_next: false,
        has_previous: false,
      },
    },
  };
}

test('profile reads and writes stay owner-scoped and discard extra response fields', async () => {
  const calls = [];
  const api = createAccountClient(async (...args) => {
    calls.push(args);
    return { data: { ...profile, password_hash: 'secret' } };
  }, 11);
  assert.deepEqual(await api.profile(), profile);
  await api.save(' Customer ', '');
  assert.deepEqual(calls[1], [
    '/customers/me',
    { method: 'PATCH', body: { full_name: 'Customer', phone: null } },
  ]);
  await assert.rejects(
    createAccountClient(async () => ({ data: { ...profile, id: 12 } }), 11).profile(),
    TypeError
  );
  await assert.rejects(
    createAccountClient(
      async () => ({ data: { ...profile, created_at: 'yesterday' } }),
      11
    ).profile(),
    TypeError
  );
});
test('email changes require current password and an owned verification result', async () => {
  const calls = [];
  const api = createAccountClient(async (...args) => {
    calls.push(args);
    return { data: { message: 'Check your inbox.', profile } };
  }, 11);
  await api.changeEmail('new@example.com', 'current secret');
  assert.deepEqual(calls[0][1].body, {
    new_email: 'new@example.com',
    current_password: 'current secret',
  });
  await api.verifyEmail('T'.repeat(64));
  assert.equal(calls[1][0], '/customers/me/email-change/verify');
  await assert.rejects(api.verifyEmail('bad'), TypeError);
  await assert.rejects(
    createAccountClient(
      async () => ({ data: { message: 'Done', profile: { ...profile, id: 99 } } }),
      11
    ).verifyEmail('T'.repeat(64)),
    TypeError
  );
});
test('session history rejects malformed pages and private fields do not reach presentation', async () => {
  const api = createSessionClient(async () =>
    page([{ ...sessionRow, refresh_token_hash: 'secret' }])
  );
  assert.deepEqual((await api.list()).items, [sessionRow]);
  const invalid = page([sessionRow]);
  invalid.data.pagination.total_pages = 4;
  await assert.rejects(createSessionClient(async () => invalid).list(), TypeError);
  await assert.rejects(
    createSessionClient(async () => page([{ ...sessionRow, is_current: 'true' }])).list(),
    TypeError
  );
  await assert.rejects(api.list(0), TypeError);
});
test('session revocation targets owned API and requires a confirmed 204 response', async () => {
  const calls = [];
  const api = createSessionClient(async (...args) => {
    calls.push(args);
    return null;
  });
  await api.revoke(2);
  assert.deepEqual(calls, [['/auth/sessions/2', { method: 'DELETE' }]]);
  await assert.rejects(api.revoke(-1), TypeError);
  await assert.rejects(createSessionClient(async () => ({})).revoke(2), TypeError);
});
test('staff writes use allowlisted endpoints and mismatched mutation responses fail closed', async () => {
  const calls = [];
  const api = createTeamClient(async (...args) => {
    calls.push(args);
    return { data: { staff: member, message: 'Invitation queued.' } };
  });
  await api.invite({ ...member, full_name: ' Staff Member ', phone: '' });
  assert.equal(calls[0][0], '/admin/staff');
  assert.equal(calls[0][1].body.phone, null);
  assert.equal('id' in calls[0][1].body, false);
  assert.equal('is_active' in calls[0][1].body, false);
  await api.resend(44);
  assert.equal(calls[1][0], '/admin/staff/44/resend-invitation');
  await assert.rejects(api.role(45, 'manager'), TypeError);
  assert.throws(() => api.role(44, 'customer'), TypeError);
  assert.throws(() => api.status(0, false), TypeError);
});
test('staff search encodes spaces safely through the actual authenticated transport', async () => {
  let url;
  const request = createTransport(async path => {
    url = path;
    return new Response(JSON.stringify(page([member])));
  }, true);
  const result = await createTeamClient(request).list(1, 'support', 'false', 'Staff Member');
  assert.equal(result.items[0].id, 44);
  assert.ok(url.includes('q=Staff%20Member'));
  assert.equal(new URL(url, 'http://local.invalid').searchParams.get('is_active'), 'false');
});
test('audit presentation projects only approved fields', async () => {
  const row = {
    id: 1,
    actor_user_id: null,
    action: 'auth.login.failed',
    session_id: null,
    ip_address_masked: '127.0.x.x',
    created_at: stamp,
  };
  const api = createAuthEventsClient(async () =>
    page([{ ...row, metadata: { password: 'untrusted' }, raw_ip: 'private' }], 25)
  );
  assert.deepEqual((await api.list()).items, [row]);
  await assert.rejects(api.list(1, 'arbitrary'), TypeError);
  await assert.rejects(api.list(1, '', '0'), TypeError);
});
test('support and inventory staff can authenticate with server-confirmed identity and permissions', async () => {
  for (const role of ['support', 'inventory']) {
    const user = { id: 44, full_name: 'Staff', role };
    const permissions = [
      'catalog.products.read',
      role === 'support' ? 'support.tickets.read' : 'inventory.read',
    ];
    const session = createManagerSession(
      async path =>
        new Response(
          JSON.stringify({
            data: path.endsWith('/auth/me')
              ? user
              : path.endsWith('/auth/permissions')
                ? { role, permissions }
                : { user, access_token: 'in-memory-token' },
          })
        )
    );
    await session.login('staff', 'password');
    assert.equal(session.snapshot().status, 'authenticated');
    const links = MANAGER_LINKS.filter(link => canManage(user, permissions, link.permission)).map(
      link => link.href
    );
    assert.equal(links.includes('/manager/team'), false);
    assert.equal(links.includes('/manager/auth-events'), false);
    assert.equal(links.includes('/manager/assistant'), false);
    assert.ok(links.includes(role === 'support' ? '/manager/support' : '/manager/inventory'));
    assert.ok(links.includes('/manager/security'));
  }
});
test('support agent uses its own endpoint and refuses management records', async () => {
  let path;
  const reply = {
    answer: 'Open support requests.',
    response_mode: 'grounded_fallback',
    provider_status: 'unconfigured',
    tools_used: ['support_queue'],
    records: [{ title: 'Request', detail: 'Open', href: '/manager/support?ticket_id=1' }],
    total_records: 1,
  };
  await createManagementAgentClient(async value => {
    path = value;
    return reply;
  }, true)('Show open requests');
  assert.equal(path, '/admin/assistant/support-message');
  await assert.rejects(
    createManagementAgentClient(
      async () => ({ ...reply, tools_used: ['list_orders'] }),
      true
    )('Show requests'),
    TypeError
  );
  await assert.rejects(
    createManagementAgentClient(
      async () => ({ ...reply, records: [{ ...reply.records[0], href: '/manager/orders/1' }] }),
      true
    )('Show requests'),
    TypeError
  );
});
test('new routes retain safe return targets and privilege requirements', () => {
  assert.equal(safeCustomerReturnTo('/account/security'), '/account/security');
  assert.equal(safeCustomerReturnTo('/account?token=secret'), '/account');
  assert.equal(safeCustomerReturnTo('/account/verify-email-change?token=secret'), '/');
  assert.equal(requiredManagerPermission('/manager/team'), 'team.manage');
  assert.equal(requiredManagerPermission('/manager/auth-events'), 'auth_audit.read');
  assert.equal(requiredManagerPermission('/manager/support-assistant'), 'assistant.support.use');
});
test('email token pages remove URL credentials and require explicit confirmation', async () => {
  const source = await readFile(
    new URL('../src/features/auth/account-token-form.tsx', import.meta.url),
    'utf8'
  );
  assert.ok(includesCode(source, 'window.history.replaceState'));
  assert.ok(includesCode(source, 'onSubmit='));
  assert.ok(includesCode(source, 'target="_blank" rel="noreferrer"'));
  assert.doesNotMatch(source, /(?:localStorage|sessionStorage)|dangerouslySetInnerHTML/);
});
