import {
  isRecord,
  isArray,
  isPositiveId,
  isNonnegativeInteger,
  isString,
  isNonemptyString,
  isNullableString,
  isTimestamp,
  isMember,
} from '../../lib/wire-validation.ts';
export type AssistantMode = 'provider' | 'grounded_fallback';
export type AssistantProviderStatus = 'configured' | 'unconfigured' | 'unavailable' | 'blocked';
export type AssistantIntent =
  | 'product_discovery'
  | 'product_recommendation'
  | 'faq'
  | 'order_lookup'
  | 'general';
export type AssistantVariant = {
  id: number;
  name: string;
  price: string;
  currency: string;
  available_quantity: string;
  is_available: boolean;
};
export type AssistantProduct = {
  product_id: number;
  name: string;
  slug: string;
  brand: string | null;
  category: string | null;
  description: string | null;
  variants: AssistantVariant[];
};
export type AssistantOrder = {
  order_number: string;
  status: string;
  payment_status: string;
  total_amount: string;
  currency: string;
  created_at: string;
};
export type AssistantSource = {
  source_type: 'knowledge_article' | 'product_catalog' | 'customer_order';
  source_id: number | null;
  title: string;
};
export type AssistantReply = {
  conversation_id: number;
  created_conversation: boolean;
  daily_requests_remaining: number | null;
  hourly_requests_remaining: number | null;
  answer: string;
  intent: AssistantIntent;
  products: AssistantProduct[];
  order: AssistantOrder | null;
  sources: AssistantSource[];
  response_mode: AssistantMode;
  provider_status: AssistantProviderStatus;
  tools_used?: string[];
};
export type ConversationSummary = {
  id: number;
  title: string;
  created_at: string;
  updated_at: string;
  last_message_at: string;
  message_count: number;
};
export type ConversationMessage = {
  id: number;
  role: 'user' | 'assistant';
  content: string;
  intent: string | null;
  response_mode: AssistantMode | null;
  created_at: string;
};
export type ConversationList = {
  items: ConversationSummary[];
  total: number;
  limit: number;
  offset: number;
};
export type ConversationDetail = ConversationSummary & { messages: ConversationMessage[] };
type AssistantClientContract = {
  list(limit?: number, offset?: number): Promise<ConversationList>;
  detail(id: number): Promise<ConversationDetail>;
  remove(id: number): Promise<boolean>;
  send(message: string, id?: number | null): Promise<AssistantReply>;
};
/** Validates responses from the owner-scoped assistant API.
 * No chat prompts, replies, product facts, order facts, or quota counters are generated client-side.
 */
export class AssistantContractError extends Error {
  constructor(message: string = 'The shopping assistant returned an unexpected response.') {
    super(message);
    this.name = 'AssistantContractError';
  }
}
function fail(message?: string): never {
  throw new AssistantContractError(message);
}
const money = (x: unknown) => isString(x) && /^(?:0|[1-9]\d{0,11})(?:\.\d{1,3})?$/.test(x);
const currency = (x: unknown) => isString(x) && /^[A-Z]{3}$/.test(x);
const maybeQuota = (x: unknown) => x === null || isNonnegativeInteger(x);
const modes = new Set(['provider', 'grounded_fallback']);
const providers = new Set(['configured', 'unconfigured', 'unavailable', 'blocked']);
const intents = new Set([
  'product_discovery',
  'product_recommendation',
  'faq',
  'order_lookup',
  'general',
]);
const sourceTypes = new Set(['knowledge_article', 'product_catalog', 'customer_order']);
const id = (x: unknown) => {
  if (!isPositiveId(x)) throw new TypeError('Choose a valid conversation.');
  return x;
};
const maxList = 50;
export function normalizeAssistantMessage(message: unknown): string {
  if (!isString(message)) throw new TypeError('Enter a message.');
  const normalized = message.trim().replace(/\s+/gu, ' ');
  if (normalized.length < 3 || normalized.length > 1200) {
    throw new TypeError('Message must contain 3 to 1200 characters.');
  }
  return normalized;
}
export function conversationIdFromQuery(raw: string | null): number | null {
  if (raw === null) return null;
  if (!/^[1-9]\d{0,14}$/.test(raw)) return -1;
  const parsed = Number(raw);
  return isPositiveId(parsed) ? parsed : -1;
}
function summary(x: unknown): ConversationSummary {
  if (
    !isRecord(x) ||
    !isPositiveId(x.id) ||
    !isNonemptyString(x.title) ||
    !isTimestamp(x.created_at) ||
    !isTimestamp(x.updated_at) ||
    !isTimestamp(x.last_message_at) ||
    !isNonnegativeInteger(x.message_count)
  ) {
    fail();
  }
  return x as ConversationSummary;
}
export function checkedConversationList(
  raw: unknown,
  { limit = 20, offset = 0 }: { limit?: number; offset?: number } = {}
): ConversationList {
  if (
    !isRecord(raw) ||
    !isArray(raw.items) ||
    !isNonnegativeInteger(raw.total) ||
    raw.limit !== limit ||
    raw.offset !== offset ||
    raw.items.length > limit ||
    raw.items.length > Math.max(0, raw.total - offset)
  ) {
    fail('Conversation pagination is inconsistent.');
  }
  const seen = new Set();
  for (const item of raw.items) {
    const validated = summary(item);
    if (seen.has(validated.id)) fail('Duplicate conversation.');
    seen.add(validated.id);
  }
  return raw as ConversationList;
}
export function checkedConversationDetail(raw: unknown, requestedId: number): ConversationDetail {
  if (
    !isPositiveId(requestedId) ||
    !isRecord(raw) ||
    !isArray(raw.messages) ||
    raw.messages.length > 50 ||
    raw.id !== requestedId
  ) {
    fail('Conversation details do not match the selected conversation.');
  }
  const validated = summary(raw);
  if (raw.messages.length > validated.message_count) fail();
  const seen = new Set();
  for (const item of raw.messages) {
    if (
      !isRecord(item) ||
      !isPositiveId(item.id) ||
      !(item.role === 'user' || item.role === 'assistant') ||
      !isString(item.content) ||
      !isTimestamp(item.created_at) ||
      !(item.intent === null || isString(item.intent)) ||
      !(item.response_mode === null || isMember(modes, item.response_mode)) ||
      seen.has(item.id)
    ) {
      fail('Conversation transcript is invalid.');
    }
    seen.add(item.id);
  }
  return raw as ConversationDetail;
}
function checkedVariant(variant: unknown) {
  if (
    !isRecord(variant) ||
    !isPositiveId(variant.id) ||
    !isNonemptyString(variant.name) ||
    !money(variant.price) ||
    !currency(variant.currency) ||
    !money(variant.available_quantity) ||
    typeof variant.is_available !== 'boolean'
  ) {
    fail('Assistant variant data is invalid.');
  }
  return variant;
}
function checkedProduct(product: unknown): AssistantProduct {
  if (
    !isRecord(product) ||
    !isPositiveId(product.product_id) ||
    !isNonemptyString(product.name) ||
    !isNonemptyString(product.slug) ||
    !isNullableString(product.brand) ||
    !isNullableString(product.category) ||
    !isNullableString(product.description) ||
    !isArray(product.variants)
  ) {
    fail('Assistant product data is invalid.');
  }
  for (const variant of product.variants) checkedVariant(variant);
  return product as AssistantProduct;
}
function checkedOrder(order: unknown) {
  if (
    !isRecord(order) ||
    !isNonemptyString(order.order_number) ||
    !isNonemptyString(order.status) ||
    !isNonemptyString(order.payment_status) ||
    !money(order.total_amount) ||
    !currency(order.currency) ||
    !isTimestamp(order.created_at)
  ) {
    fail('Assistant order data is invalid.');
  }
  return order;
}
export function checkedAssistantReply(
  raw: unknown,
  expectedConversation: number | null = null
): AssistantReply {
  if (
    !isRecord(raw) ||
    !isPositiveId(raw.conversation_id) ||
    typeof raw.created_conversation !== 'boolean' ||
    !maybeQuota(raw.daily_requests_remaining) ||
    !maybeQuota(raw.hourly_requests_remaining) ||
    !isNonemptyString(raw.answer) ||
    !isMember(intents, raw.intent) ||
    !isArray(raw.products) ||
    !isArray(raw.sources) ||
    !isMember(modes, raw.response_mode) ||
    !isMember(providers, raw.provider_status) ||
    !(raw.order === null || isRecord(raw.order))
  ) {
    fail('Assistant reply is invalid.');
  }
  if (
    raw.tools_used !== undefined &&
    (!isArray(raw.tools_used) ||
      raw.tools_used.length > 1 ||
      raw.tools_used.some(
        tool =>
          typeof tool !== 'string' ||
          !['search_products', 'read_store_help', 'lookup_my_order'].includes(tool)
      ))
  ) {
    fail('Assistant tool trace is invalid.');
  }
  if (expectedConversation !== null && raw.conversation_id !== expectedConversation) {
    fail('The assistant replied to a different conversation.');
  }
  if (expectedConversation !== null && raw.created_conversation) {
    fail('The assistant unexpectedly created another conversation.');
  }
  if (expectedConversation === null && !raw.created_conversation) {
    fail('The server did not confirm a new conversation.');
  }
  const productIds = new Set();
  for (const product of raw.products) {
    const validated = checkedProduct(product);
    if (productIds.has(validated.product_id)) fail('Duplicate recommendation.');
    productIds.add(validated.product_id);
  }
  if (raw.order !== null) checkedOrder(raw.order);
  for (const source of raw.sources) {
    if (
      !isRecord(source) ||
      !isMember(sourceTypes, source.source_type) ||
      !(source.source_id === null || isPositiveId(source.source_id)) ||
      !isNonemptyString(source.title)
    ) {
      fail('Assistant sources are invalid.');
    }
  }
  return raw as AssistantReply;
}
export function orderSourceId(reply: AssistantReply): number | null {
  if (!reply.order) return null;
  const matching = reply.sources.find(
    source =>
      source.source_type === 'customer_order' &&
      source.title === reply.order!.order_number &&
      isPositiveId(source.source_id)
  );
  return matching?.source_id ?? null;
}
export function formatAssistantDate(value: string): string {
  return isTimestamp(value) ? new Date(value).toLocaleString('en-BD') : 'Date unavailable';
}
export function createAssistantClient(
  request: (path: string, options?: { method?: string; body?: unknown }) => Promise<unknown>
): AssistantClientContract {
  if (typeof request !== 'function') {
    throw new TypeError('Authenticated customer transport required.');
  }
  const base = '/customers/me/assistant';
  return Object.freeze<AssistantClientContract>({
    async list(limit = 20, offset = 0) {
      if (
        !Number.isSafeInteger(limit) ||
        limit < 1 ||
        limit > maxList ||
        !isNonnegativeInteger(offset) ||
        offset > 10000
      ) {
        throw new TypeError('Invalid conversation page.');
      }
      return checkedConversationList(
        await request(`${base}/conversations?limit=${limit}&offset=${offset}`),
        { limit, offset }
      );
    },
    async detail(conversationId) {
      const conversation = id(conversationId);
      return checkedConversationDetail(
        await request(`${base}/conversations/${conversation}`),
        conversation
      );
    },
    async remove(conversationId) {
      const conversation = id(conversationId);
      const result = await request(`${base}/conversations/${conversation}`, { method: 'DELETE' });
      if (result !== null && result !== undefined) fail('Conversation deletion was not confirmed.');
      return true;
    },
    async send(message, conversationId = null) {
      const normalized = normalizeAssistantMessage(message);
      const conversation = conversationId === null ? null : id(conversationId);
      return checkedAssistantReply(
        await request(`${base}/message`, {
          method: 'POST',
          body: { message: normalized, conversation_id: conversation },
        }),
        conversation
      );
    },
  });
}

/** Presentation-only helpers. Never create server facts or retry a mutation. */
export const assistantPrompts: ReadonlyArray<{ label: string; message: string }> = [
  { label: 'Find products', message: 'Help me find products for my business.' },
  { label: 'Shop within a budget', message: 'Recommend products under ৳500.' },
  { label: 'Delivery information', message: 'What are the delivery options?' },
  { label: 'My orders', message: 'How can I check my order status?' },
];
export function isUncertainAssistantMutation(error: unknown): boolean {
  // Only explicit client-side HTTP rejections are treated as definitive.
  const status = (error as { status?: unknown } | null)?.status;
  return typeof status !== 'number' || ![400, 401, 403, 404, 409, 422, 429].includes(status);
}
export function confirmedReplyMessage(
  messages: ConversationMessage[],
  recent: { reply: AssistantReply; message: string; previousIds: number[] } | null
): number | null {
  if (!recent) return null;
  // Match the latest submitted pair, not any historical answer with identical text.
  const known = new Set(recent.previousIds);
  for (let index = 1; index < messages.length; index++) {
    const last = messages[index];
    const previous = messages[index - 1];
    if (
      last.role === 'assistant' &&
      previous.role === 'user' &&
      last.content === recent.reply.answer &&
      previous.content === recent.message &&
      !known.has(last.id) &&
      !known.has(previous.id)
    ) {
      return last.id;
    }
  }
  return null;
}
