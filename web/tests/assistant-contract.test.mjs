import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  AssistantContractError,
  checkedConversationList,
  checkedConversationDetail,
  checkedAssistantReply,
  createAssistantClient,
  normalizeAssistantMessage,
  conversationIdFromQuery,
  orderSourceId,
} from '../src/features/assistant/assistant-client.ts';
import { createCustomerSession } from '../src/features/auth/customer-session.ts';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const source = file => readFileSync(resolve(root, file), 'utf8');
const time = '2026-11-20T10:00:00+00:00';
const summary = {
  id: 13,
  title: 'Grocery suggestions',
  created_at: time,
  updated_at: time,
  last_message_at: time,
  message_count: 2,
};
const listing = { items: [summary], total: 1, limit: 20, offset: 0 };
const detail = {
  ...summary,
  messages: [
    {
      id: 101,
      role: 'user',
      content: 'Suggest <script>alert(1)</script>',
      intent: 'product_recommendation',
      response_mode: null,
      created_at: time,
    },
    {
      id: 102,
      role: 'assistant',
      content: 'Try the catalog.',
      intent: 'product_recommendation',
      response_mode: 'grounded_fallback',
      created_at: time,
    },
  ],
};
const variant = {
  id: 72,
  name: '500 g',
  price: '220.00',
  currency: 'BDT',
  available_quantity: '13.000',
  is_available: true,
};
const product = {
  product_id: 65,
  name: 'Rice <img src=x onerror=alert(1)>',
  slug: 'rice-500g',
  brand: 'A brand',
  category: 'Food',
  description: null,
  variants: [variant],
};
const order = {
  order_number: 'COD-ABC-123',
  status: 'processing',
  payment_status: 'unpaid',
  total_amount: '500.00',
  currency: 'BDT',
  created_at: time,
};
const reply = {
  conversation_id: 13,
  created_conversation: false,
  daily_requests_remaining: 5,
  hourly_requests_remaining: 2,
  answer: 'Here is a grounded <b>answer</b>.',
  intent: 'product_recommendation',
  products: [product],
  order,
  sources: [
    { source_type: 'product_catalog', source_id: 65, title: product.name },
    { source_type: 'customer_order', source_id: 9, title: order.order_number },
    { source_type: 'knowledge_article', source_id: 3, title: 'Delivery terms' },
  ],
  response_mode: 'grounded_fallback',
  provider_status: 'unavailable',
};
function response(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => null },
    text: async () => JSON.stringify(body),
  };
}
const user = { id: 6, role: 'customer', full_name: 'Test Customer', email: null };

test('conversation query parser forbids bad/injected IDs and supports new conversation', () => {
  assert.equal(conversationIdFromQuery(null), null);
  assert.equal(conversationIdFromQuery('13'), 13);
  for (const value of [
    '0',
    '-1',
    '13.0',
    '13&role=admin',
    '1e3',
    'javascript:alert(1)',
    '00013',
    String(Number.MAX_SAFE_INTEGER + 1),
  ]) {
    assert.equal(conversationIdFromQuery(value), -1);
  }
});
test('list enforces API pagination, unique owned conversation summaries and timestamps', () => {
  assert.equal(checkedConversationList(listing).items[0].id, 13);
  const invalid = [
    { ...listing, limit: 50 },
    { ...listing, total: 0 },
    { ...listing, items: [summary, summary] },
    { ...listing, items: [{ ...summary, created_at: 'later' }] },
    { ...listing, offset: 1 },
  ];
  for (const item of invalid) {
    assert.throws(() => checkedConversationList(item), AssistantContractError);
  }
});
test('detail uses backend persisted transcript and refuses mismatched conversation IDs', () => {
  assert.equal(
    checkedConversationDetail(detail, 13).messages[0].content,
    'Suggest <script>alert(1)</script>'
  );
  assert.throws(() => checkedConversationDetail(detail, 12), AssistantContractError);
  assert.throws(
    () =>
      checkedConversationDetail(
        { ...detail, messages: [...detail.messages, detail.messages[0]] },
        13
      ),
    AssistantContractError
  );
  assert.throws(
    () =>
      checkedConversationDetail(
        { ...detail, messages: [{ ...detail.messages[0], role: 'system' }, detail.messages[1]] },
        13
      ),
    AssistantContractError
  );
  assert.throws(
    () => checkedConversationDetail({ ...detail, message_count: 1 }, 13),
    AssistantContractError
  );
});
test('provider and deterministic fallback replies are validated, not invented client-side', () => {
  assert.equal(checkedAssistantReply(reply, 13).answer, reply.answer);
  assert.equal(reply.response_mode, 'grounded_fallback');
  assert.equal(
    checkedAssistantReply(
      { ...reply, response_mode: 'provider', provider_status: 'configured' },
      13
    ).response_mode,
    'provider'
  );
  assert.equal(
    checkedAssistantReply({ ...reply, provider_status: 'blocked' }, 13).provider_status,
    'blocked'
  );
  assert.equal(orderSourceId(reply), 9);
  assert.equal(orderSourceId({ ...reply, sources: reply.sources.slice(0, 1) }), null);
  for (const bad of [
    { ...reply, conversation_id: 99 },
    { ...reply, created_conversation: true },
    { ...reply, products: [{ ...product, variants: [{ ...variant, price: '<script>' }] }] },
    { ...reply, order: { ...order, total_amount: -10 } },
    { ...reply, response_mode: 'guessed' },
    { ...reply, daily_requests_remaining: -1 },
    { ...reply, sources: [{ ...reply.sources[0], source_type: 'admin' }] },
  ]) {
    assert.throws(() => checkedAssistantReply(bad, 13), AssistantContractError);
  }
});
test('normalization mirrors server request bounds; no requests for malformed inputs', async () => {
  assert.equal(normalizeAssistantMessage('  suggest\n  rice  '), 'suggest rice');
  for (const raw of ['', 'hi', '  x  ', 'a'.repeat(1201), 2]) {
    assert.throws(() => normalizeAssistantMessage(raw), TypeError);
  }
  let requested = false;
  const client = createAssistantClient(async () => {
    requested = true;
    return reply;
  });
  await assert.rejects(client.send('x'), TypeError);
  await assert.rejects(client.send('recommend rice', 0), TypeError);
  await assert.rejects(client.detail('13'), TypeError);
  await assert.rejects(client.remove(-1), TypeError);
  await assert.rejects(client.list(51, 0), TypeError);
  await assert.rejects(client.list(20, 10001), TypeError);
  assert.equal(requested, false);
});
test('client uses only owner-scoped exact read/POST/DELETE endpoints and server reply facts', async () => {
  const calls = [];
  const client = createAssistantClient(async (path, options) => {
    calls.push([path, options]);
    if (path.includes('?')) return listing;
    if (path.endsWith('/message')) return reply;
    if (options?.method === 'DELETE') return null;
    return detail;
  });
  assert.equal((await client.list()).total, 1);
  assert.equal((await client.detail(13)).id, 13);
  assert.equal((await client.send('  recommend    rice  ', 13)).products[0].product_id, 65);
  assert.equal(await client.remove(13), true);
  assert.deepEqual(calls, [
    ['/customers/me/assistant/conversations?limit=20&offset=0', undefined],
    ['/customers/me/assistant/conversations/13', undefined],
    [
      '/customers/me/assistant/message',
      { method: 'POST', body: { message: 'recommend rice', conversation_id: 13 } },
    ],
    ['/customers/me/assistant/conversations/13', { method: 'DELETE' }],
  ]);
});
test('new conversation carries null ID but requires valid backend-issued conversation ID', async () => {
  const client = createAssistantClient(async () => ({ ...reply, created_conversation: true }));
  assert.equal((await client.send('recommend rice')).conversation_id, 13);
  const broken = createAssistantClient(async () => ({
    ...reply,
    conversation_id: null,
    created_conversation: true,
  }));
  await assert.rejects(broken.send('recommend rice'), AssistantContractError);
  const failedDelete = createAssistantClient(async () => ({ message: 'not deleted' }));
  await assert.rejects(failedDelete.remove(13), AssistantContractError);
});
test('authenticated transport uses customer bearer held in memory, cookie and no-store', async () => {
  const calls = [];
  const session = createCustomerSession(async (path, options) => {
    calls.push([path, options]);
    if (path === '/api/v1/auth/refresh') {
      return response(200, { data: { access_token: 'memory-token', user } });
    }
    if (path === '/api/v1/auth/me') return response(200, { data: user });
    if (path.endsWith('/message')) return response(200, reply);
    if (path.includes('/conversations?')) return response(200, listing);
    if (path.endsWith('/conversations/13')) return response(200, detail);
    return response(404, { detail: 'No such endpoint' });
  });
  await session.bootstrap();
  const client = createAssistantClient((path, options) => session.request(path, options));
  assert.equal((await client.send('show me rice', 13)).answer, reply.answer);
  assert.equal((await client.list()).total, 1);
  assert.equal((await client.detail(13)).messages.length, 2);
  const api = calls.filter(([path]) => path.includes('/customers/me/assistant'));
  assert.equal(api.length, 3);
  for (const [, options] of api) {
    assert.equal(options.headers.Authorization, 'Bearer memory-token');
    assert.equal(options.credentials, 'include');
    assert.equal(options.cache, 'no-store');
  }
  assert.equal('access_token' in session.snapshot(), false);
});
test('backend owns conversation permission checks, quota, safety filter and read-only model actions', () => {
  const routes = source('../backend/app/api/customer_assistant.py');
  const service = source('../backend/app/services/customer_assistant.py');
  assert.match(routes, /require_permissions\(Permission\.CUSTOMER_ASSISTANT_USE\)/);
  assert.match(routes, /prefix="\/customers\/me\/assistant"/);
  assert.match(routes, /@router\.post\(/);
  assert.match(routes, /@router\.delete\(/);
  assert.match(routes, /from app\.api\.http import [^\n]*private_response/);
  assert.equal((routes.match(/private_response\(response\)/g) || []).length, 4);
  const sharedHttp = source('../backend/app/api/http.py');
  assert.match(sharedHttp, /"Cache-Control"\] = "private, no-store"/);
  assert.match(sharedHttp, /"Pragma"\] = "no-cache"/);
  assert.match(service, /get_owned_conversation/);
  assert.match(service, /delete_owned_conversation/);
  assert.match(service, /RateLimitExceededError/);
  assert.match(service, /is_prompt_injection/);
  assert.match(service, /cannot invoke tools or mutate commerce data/);
});
test('Next protected UI renders untrusted text via React, and never invents or executes AI side effects', () => {
  const panel = source('src/features/assistant/assistant-panel.tsx');
  const core = source('src/features/assistant/assistant-client.ts');

  assert.match(panel, /role="log"/);
  assert.match(panel, /message\.content/);
  assert.match(panel, /reply\.products/);
  assert.match(panel, /reply\.sources/);
  assert.match(panel, /reply\.order/);
  assert.match(panel, /ConfirmationDialog/);
  assert.doesNotMatch(panel, /window\.confirm/);
  assert.match(panel, /router\.replace\(`\/assistant\?conversation_id=/);
  assert.match(panel, /currentOwner\.current/);
  assert.match(source('src/features/assistant/assistant-history.tsx'), /is-current/);
  assert.match(panel, /FastAPI returned grounded guidance/);
  for (const value of [panel, core]) {
    assert.doesNotMatch(
      value,
      /dangerouslySetInnerHTML|innerHTML|localStorage|sessionStorage|Math\.random|eval\(|\/admin\/|\/manager\/|\/cart\/items|\/checkout\/orders/
    );
  }
});
