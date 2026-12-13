import test from 'node:test';
import assert from 'node:assert/strict';
import { checkedManagementReply } from '../src/features/assistant/management-client.ts';
import {
  checkedTicketDetail,
  createSupportClient,
  createKnowledgeClient,
} from '../src/features/support/support-client.ts';
import {
  requiredManagerPermission,
  safeManagerReturnTo,
} from '../src/features/workspace/workspace-access.ts';

const stamp = '2026-12-06T10:00:00Z';
const ticket = {
  id: 1,
  ticket_number: 'SS-ONE',
  subject: 'Delivery question',
  status: 'open',
  priority: 'normal',
  order_id: null,
  created_at: stamp,
  updated_at: stamp,
};
const detail = {
  ticket,
  messages: [
    { id: 1, body: 'Please help.', from_staff: false, internal: false, created_at: stamp },
  ],
  total_messages: 1,
};
const answer = {
  answer: 'Review the stock record.',
  response_mode: 'grounded_fallback',
  provider_status: 'unconfigured',
  tools_used: ['inventory_alerts'],
  records: [{ title: 'Low stock', detail: 'Quantity 2', href: '/manager/inventory?variant_id=7' }],
  total_records: 1,
};

test('management agent accepts application records and rejects external or unexpected actions', () => {
  assert.equal(checkedManagementReply(answer).records.length, 1);
  for (const href of [
    'https://evil.example/',
    '//evil.example/',
    '/manager/orders/1/cancel',
    '/manager/inventory?variant_id=-1',
  ]) {
    assert.throws(() =>
      checkedManagementReply({ ...answer, records: [{ ...answer.records[0], href }] })
    );
  }
  assert.throws(() => checkedManagementReply({ ...answer, tools_used: ['execute_sql'] }));
  assert.throws(() => checkedManagementReply({ ...answer, total_records: 0 }));
});

test('customer support rejects internal notes and mismatched ticket responses', async () => {
  assert.equal(checkedTicketDetail(detail).ticket.id, 1);
  const internal = { ...detail, messages: [{ ...detail.messages[0], internal: true }] };
  assert.throws(() => checkedTicketDetail(internal));
  assert.equal(checkedTicketDetail(internal, true).messages[0].internal, true);
  const api = createSupportClient(async () => detail);
  await assert.rejects(api.detail(2));
  await assert.rejects(api.reply(1, 'Private', true));
});

test('support writes use the authenticated owner route and explicit staff note flag', async () => {
  const calls = [];
  const request = async (path, options) => {
    calls.push([path, options]);
    return detail;
  };
  await createSupportClient(request).create('Question', 'Message', null);
  assert.equal(calls[0][0], '/customers/me/support');
  assert.deepEqual(calls[0][1].body, { subject: 'Question', message: 'Message', order_id: null });
  await createSupportClient(request, true).reply(1, 'Staff investigation', true);
  assert.deepEqual(calls[1][1].body, { message: 'Staff investigation', internal: true });
});

test('support response validation rejects malformed paging and unsafe resource identifiers', async () => {
  const api = createSupportClient(async () => ({
    items: [ticket],
    total: 0,
    offset: 0,
    limit: 20,
  }));
  await assert.rejects(api.list());
  await assert.rejects(api.detail(Number.MAX_SAFE_INTEGER + 1));
  await assert.rejects(api.list(0, 'made-up'));
});

test('knowledge editing sends the intended article fields through staff APIs', async () => {
  const draft = {
    slug: 'delivery-help',
    title: 'Delivery help',
    category: 'Delivery',
    content: 'Delivery guidance.',
    is_published: true,
  };
  const calls = [];
  const api = createKnowledgeClient(async (path, options) => {
    calls.push([path, options]);
    return { ...draft, id: 7, updated_at: stamp };
  });
  await api.save(draft, 7);
  assert.equal(calls[0][0], '/admin/knowledge/7');
  assert.equal(calls[0][1].method, 'PUT');
  assert.deepEqual(calls[0][1].body, draft);
});

test('new management screens carry explicit permissions and safe return routes', () => {
  for (const [path, permission] of [
    ['/manager/assistant', 'assistant.manager.use'],
    ['/manager/support', 'support.tickets.read'],
    ['/manager/knowledge', 'knowledge_base.manage'],
  ]) {
    assert.equal(requiredManagerPermission(path), permission);
    assert.equal(safeManagerReturnTo(path), path);
  }
});
