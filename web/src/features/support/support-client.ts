import type { RequestOptions } from '../auth/session-transport.ts';
import {
  isRecord,
  isString,
  isPositiveId,
  isTimestamp,
  isNonnegativeInteger,
} from '../../lib/wire-validation.ts';

export type SupportRequest = (path: string, options?: RequestOptions) => Promise<unknown>;
export const TICKET_STATUSES = [
  'open',
  'in_progress',
  'waiting_customer',
  'resolved',
  'closed',
] as const;
export type TicketStatus = (typeof TICKET_STATUSES)[number];
export type Ticket = {
  id: number;
  ticket_number: string;
  subject: string;
  status: TicketStatus;
  priority: string;
  order_id: number | null;
  created_at: string;
  updated_at: string;
};
export type SupportMessage = {
  id: number;
  body: string;
  from_staff: boolean;
  internal: boolean;
  created_at: string;
};
export type TicketDetail = { ticket: Ticket; messages: SupportMessage[]; total_messages: number };
export type SupportPage<T> = { items: T[]; total: number; limit: number; offset: number };
export type ArticleWrite = {
  slug: string;
  title: string;
  category: string;
  content: string;
  is_published: boolean;
};
export type Article = ArticleWrite & { id: number; updated_at: string };

function fail(): never {
  throw new TypeError('SmartStock returned an invalid support response.');
}
function ticket(raw: unknown): Ticket {
  if (
    !isRecord(raw) ||
    !isPositiveId(raw.id) ||
    !isString(raw.ticket_number) ||
    !isString(raw.subject) ||
    !TICKET_STATUSES.includes(raw.status as TicketStatus) ||
    !isString(raw.priority) ||
    !(raw.order_id === null || isPositiveId(raw.order_id)) ||
    !isTimestamp(raw.created_at) ||
    !isTimestamp(raw.updated_at)
  ) {
    fail();
  }
  return raw as Ticket;
}
function page<T>(raw: unknown, parse: (row: unknown) => T): SupportPage<T> {
  if (
    !isRecord(raw) ||
    !Array.isArray(raw.items) ||
    !isNonnegativeInteger(raw.total) ||
    !isPositiveId(raw.limit) ||
    raw.limit > 50 ||
    !isNonnegativeInteger(raw.offset) ||
    raw.items.length > raw.limit ||
    raw.items.length > raw.total
  ) {
    fail();
  }
  return { items: raw.items.map(parse), total: raw.total, limit: raw.limit, offset: raw.offset };
}
export function checkedTicketDetail(raw: unknown, staff = false): TicketDetail {
  if (
    !isRecord(raw) ||
    !Array.isArray(raw.messages) ||
    !isNonnegativeInteger(raw.total_messages) ||
    raw.messages.length > 100 ||
    raw.messages.length > raw.total_messages
  ) {
    fail();
  }
  const messages = raw.messages.map(row => {
    if (
      !isRecord(row) ||
      !isPositiveId(row.id) ||
      !isString(row.body) ||
      typeof row.from_staff !== 'boolean' ||
      typeof row.internal !== 'boolean' ||
      !isTimestamp(row.created_at) ||
      (!staff && row.internal)
    ) {
      fail();
    }
    return row as SupportMessage;
  });
  return { ticket: ticket(raw.ticket), messages, total_messages: raw.total_messages };
}
function article(raw: unknown): Article {
  if (
    !isRecord(raw) ||
    !isPositiveId(raw.id) ||
    !isString(raw.slug) ||
    !isString(raw.title) ||
    !isString(raw.category) ||
    !isString(raw.content) ||
    typeof raw.is_published !== 'boolean' ||
    !isTimestamp(raw.updated_at)
  ) {
    fail();
  }
  return raw as Article;
}
export function createSupportClient(request: SupportRequest, staff = false) {
  const base = staff ? '/admin/support' : '/customers/me/support';
  const checkedId = (id: number) => {
    if (!isPositiveId(id)) fail();
    return id;
  };
  return {
    async list(offset = 0, status = '') {
      if (
        !isNonnegativeInteger(offset) ||
        (status && !TICKET_STATUSES.includes(status as TicketStatus))
      ) {
        fail();
      }
      const filter = status ? '&status=' + encodeURIComponent(status) : '';
      return page(await request(`${base}?limit=20&offset=${offset}${filter}`), ticket);
    },
    async detail(id: number) {
      const result = checkedTicketDetail(await request(`${base}/${checkedId(id)}`), staff);
      if (result.ticket.id !== id) fail();
      return result;
    },
    async create(subject: string, message: string, orderId: number | null) {
      if (staff || (orderId !== null && !isPositiveId(orderId))) fail();
      return checkedTicketDetail(
        await request(base, { method: 'POST', body: { subject, message, order_id: orderId } })
      );
    },
    async reply(id: number, message: string, internal = false) {
      if (internal && !staff) fail();
      const result = checkedTicketDetail(
        await request(`${base}/${checkedId(id)}/messages`, {
          method: 'POST',
          body: { message, ...(staff ? { internal } : {}) },
        }),
        staff
      );
      if (result.ticket.id !== id) fail();
      return result;
    },
    async update(id: number, status: TicketStatus) {
      if (!staff || !TICKET_STATUSES.includes(status)) fail();
      const result = checkedTicketDetail(
        await request(`${base}/${checkedId(id)}`, { method: 'PATCH', body: { status } }),
        true
      );
      if (result.ticket.id !== id) fail();
      return result;
    },
  };
}
export function createKnowledgeClient(request: SupportRequest) {
  return {
    async list(offset = 0) {
      if (!isNonnegativeInteger(offset)) fail();
      return page(await request(`/admin/knowledge?limit=20&offset=${offset}`), article);
    },
    async save(draft: ArticleWrite, id: number | null) {
      if (id !== null && !isPositiveId(id)) fail();
      return article(
        await request('/admin/knowledge' + (id === null ? '' : '/' + id), {
          method: id === null ? 'POST' : 'PUT',
          body: draft,
        })
      );
    },
  };
}
