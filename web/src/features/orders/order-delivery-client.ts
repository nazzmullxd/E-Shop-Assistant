import type { OrderStatus, OrderSummary, OrderDetail } from './orders-client.ts';
import { checkedOrderPage, checkedOrderDetail } from './orders-client.ts';
import {
  isRecord,
  isArray,
  isPositiveId,
  isNonemptyString,
  isNullableString,
  isTimestamp,
  isPage,
  isConsistentPage,
  type Page,
  isNonnegativeInteger,
} from '../../lib/wire-validation.ts';
export type ManagerOrderSummary = OrderSummary & { customer_id: number };
export type ManagerOrderDetail = OrderDetail & { customer_id: number };
export type AdminPage<T> = Page<T>;
export type Zone = {
  id: number;
  name: string;
  code: string;
  description: string | null;
  delivery_fee: string;
  free_delivery_threshold: string | null;
  minimum_order_amount: string;
  is_active: boolean;
  active_coverage_count: number;
};
export type ZoneChanges = Partial<
  Pick<Zone, 'delivery_fee' | 'free_delivery_threshold' | 'minimum_order_amount' | 'is_active'>
>;
export type DeliveryItem = {
  id: number;
  order_number: string;
  status: 'packed' | 'out_for_delivery';
  recipient_name: string;
  recipient_phone: string;
  address_line1: string;
  area: string | null;
  city: string;
  postal_code: string | null;
  delivery_fee: string;
  total_amount: string;
  currency: 'BDT';
  created_at: string;
  updated_at: string;
};
export type StatusOptions = { note?: string; cod_cash_collected?: boolean };
export interface ManagerSession {
  request(
    path: string,
    options?: { method?: string; body?: unknown; signal?: AbortSignal }
  ): Promise<unknown>;
}
type OrderStatusPayload = {
  status: string;
  note: string | null;
  cod_cash_collected: boolean;
};
type CancelOrderPayload = { reason: string };
type ManagerOrdersClientContract = {
  list(filters?: { page?: number; status?: string }): Promise<AdminPage<ManagerOrderSummary>>;
  detail(id: number): Promise<ManagerOrderDetail>;
  transition(
    id: number,
    current: string,
    target: string,
    options?: StatusOptions
  ): Promise<ManagerOrderDetail>;
  cancel(id: number, reason: string): Promise<ManagerOrderDetail>;
};
type DeliveryClientContract = {
  queue(page?: number): Promise<AdminPage<DeliveryItem>>;
  zones(): Promise<Zone[]>;
  updateZone(id: number, changes: ZoneChanges): Promise<Zone>;
  transition(
    id: number,
    current: string,
    target: string,
    options?: StatusOptions
  ): Promise<ManagerOrderDetail>;
};
/** Manager order fulfillment, cash-on-delivery processing and zone pricing.
 * Uses the existing manager session and server-owned pricing, inventory, payment,
 * fulfillment and order-history transactions; no client-side record fabrication.
 */

export class ManagerOrderError extends Error {
  constructor(message: string = 'Invalid manager order or delivery response.') {
    super(message);
    this.name = 'ManagerOrderError';
  }
}
export const ORDER_PERMISSIONS: {
  readonly read: string;
  readonly fulfill: string;
  readonly cancel: string;
  readonly delivery: string;
} = Object.freeze({
  read: 'orders.read',
  fulfill: 'orders.fulfill',
  cancel: 'orders.cancel',
  delivery: 'delivery.manage',
});
export const ORDER_STATUSES: readonly OrderStatus[] = Object.freeze([
  'pending',
  'confirmed',
  'processing',
  'packed',
  'out_for_delivery',
  'delivered',
  'cancelled',
  'failed_delivery',
]);
const NEXT = Object.freeze({
  pending: 'confirmed',
  confirmed: 'processing',
  processing: 'packed',
  packed: 'out_for_delivery',
  out_for_delivery: 'delivered',
});

const money = (x: unknown) =>
  typeof x === 'string' &&
  /^(?:0|[1-9]\d{0,11})(?:\.\d{1,2})?$/.test(x) &&
  x.replace('.', '').length <= 12;
const failed: (message?: string) => never = (message?: string): never => {
  throw new ManagerOrderError(message || 'Unexpected manager response from the API.');
};
export function managerOrderId(raw: unknown): number {
  if (!isPositiveId(raw)) return failed('Choose a valid order or delivery zone.');
  return raw;
}
export function managerPage(raw: unknown): number {
  if (!isPositiveId(raw) || raw > 1000000) return failed('Choose a valid page number.');
  return raw;
}
function pageResult(raw: unknown) {
  if (!isPage(raw)) failed();
  if (!isConsistentPage(raw)) failed('Invalid pagination response.');
  return raw;
}
export function managerOrdersQuery({
  page = 1,
  status = '',
}: { page?: number; status?: string } = {}): string {
  const query = new URLSearchParams({ page: String(managerPage(page)), page_size: '20' });
  if (status !== '') {
    if (!ORDER_STATUSES.includes(status as OrderStatus)) failed('Unknown order status filter.');
    query.set('status', status);
  }
  return query.toString();
}
export function checkedManagerOrderPage(raw: unknown): AdminPage<ManagerOrderSummary> {
  const base = checkedOrderPage(raw) as AdminPage<ManagerOrderSummary>; // Customer and manager order summaries share the documented monetary/line-item contract.
  for (const order of base.data) if (!isPositiveId(order.customer_id)) failed();
  return base;
}
export function checkedManagerOrderDetail(raw: unknown): ManagerOrderDetail {
  const order = checkedOrderDetail(raw) as ManagerOrderDetail;
  if (!isPositiveId(order.customer_id)) failed('Order is missing its customer identifier.');
  return order;
}
export function nextOrderStatus(status: string): OrderStatus | null {
  return Object.hasOwn(NEXT, status) ? NEXT[status as keyof typeof NEXT] : null;
}
export function orderStatusPayload(
  status: string,
  { note = '', cod_cash_collected = false }: StatusOptions = {}
): OrderStatusPayload {
  if (!(Object.values(NEXT) as string[]).includes(status)) {
    failed('The requested fulfillment status is not supported.');
  }
  if (typeof cod_cash_collected !== 'boolean') {
    failed('Cash collection confirmation must be explicit.');
  }
  if (note !== null && typeof note !== 'string') failed('Status note must be text.');
  const trimmed = (note ?? '').trim().replace(/\s+/g, ' ');
  if (trimmed.length > 500) failed('Status note must be 500 characters or fewer.');
  if (status === 'delivered' && !cod_cash_collected) {
    failed('Confirm COD cash collection before completing delivery.');
  }
  if (status !== 'delivered' && cod_cash_collected) {
    failed('Cash collection may only be confirmed for delivery completion.');
  }
  return { status, note: trimmed || null, cod_cash_collected };
}
export function cancelOrderPayload(reason: string): CancelOrderPayload {
  if (typeof reason !== 'string') failed('Provide a cancellation reason.');
  const normalized = reason.trim().replace(/\s+/g, ' ');
  if (normalized.length < 3 || normalized.length > 500) {
    failed('Cancellation reason must be 3–500 characters.');
  }
  return { reason: normalized };
}
const ZONE_KEYS = new Set([
  'delivery_fee',
  'free_delivery_threshold',
  'minimum_order_amount',
  'is_active',
]);
export function zoneMoney(raw: unknown): string {
  const input = typeof raw === 'string' ? raw.trim() : '';
  if (!money(input)) {
    failed('Enter a nonnegative amount with at most two decimal places (12 digits maximum).');
  }
  return input;
}
export function zonePricingPayload(changes: unknown): ZoneChanges {
  if (!isRecord(changes)) failed('Select at least one zone field.');
  const payload: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(changes)) {
    if (!ZONE_KEYS.has(key)) failed('Unsupported zone field.');
    if (key === 'is_active') {
      if (typeof value !== 'boolean') failed('Zone active state must be true or false.');
      payload[key] = value;
    } else if (key === 'free_delivery_threshold' && value === null) {
      payload[key] = null;
    } else {
      payload[key] = zoneMoney(value);
    }
  }
  if (!Object.keys(payload).length) failed('Choose a zone field to update.');
  return payload as ZoneChanges;
}
function checkedZone(raw: unknown): Zone {
  if (
    !isRecord(raw) ||
    !isPositiveId(raw.id) ||
    !isNonemptyString(raw.name) ||
    !isNonemptyString(raw.code) ||
    !isNullableString(raw.description) ||
    !money(raw.delivery_fee) ||
    !money(raw.minimum_order_amount) ||
    !(raw.free_delivery_threshold === null || money(raw.free_delivery_threshold)) ||
    typeof raw.is_active !== 'boolean' ||
    !isNonnegativeInteger(raw.active_coverage_count)
  ) {
    failed('Invalid delivery zone returned by API.');
  }
  return raw as Zone;
}
export function checkedZones(raw: unknown): Zone[] {
  if (!isRecord(raw) || !isArray(raw.data)) failed();
  const ids = new Set();
  return raw.data.map(value => {
    const z = checkedZone(value);
    if (ids.has(z.id)) failed('Repeated zone ID.');
    ids.add(z.id);
    return z;
  });
}
function checkedZoneUpdate(raw: unknown, expectedId: number) {
  if (!isRecord(raw)) failed();
  const zone = checkedZone(raw.data);
  if (zone.id !== expectedId) failed('Updated zone does not match the selected zone.');
  return zone;
}
export function checkedDeliveryQueue(raw: unknown): AdminPage<DeliveryItem> {
  const page = pageResult(raw);
  const ids = new Set();
  for (const row of page.data) {
    if (
      !isRecord(row) ||
      !isPositiveId(row.id) ||
      !isNonemptyString(row.order_number) ||
      !(row.status === 'packed' || row.status === 'out_for_delivery') ||
      !isNonemptyString(row.recipient_name) ||
      !isNonemptyString(row.recipient_phone) ||
      !isNonemptyString(row.address_line1) ||
      !isNullableString(row.area) ||
      !isNonemptyString(row.city) ||
      !isNullableString(row.postal_code) ||
      !money(row.delivery_fee) ||
      !money(row.total_amount) ||
      row.currency !== 'BDT' ||
      !isTimestamp(row.created_at) ||
      !isTimestamp(row.updated_at) ||
      ids.has(row.id)
    ) {
      failed('Invalid delivery queue item.');
    }
    ids.add(row.id);
  }
  return { data: page.data as DeliveryItem[], pagination: page.pagination };
}
export function managerErrorMessage(error: unknown): string {
  return error instanceof Error && error.message
    ? error.message
    : 'Request was not confirmed by FastAPI.';
}
function authenticatedClient(session: ManagerSession, getPermissions: () => readonly string[]) {
  if (!session || typeof session.request !== 'function' || typeof getPermissions !== 'function') {
    failed('A manager session is required.');
  }
  const need = (permission: string) => {
    if (!getPermissions().includes(permission)) {
      failed('This staff account lacks permission for this operation.');
    }
  };
  return { need, request: session.request.bind(session) };
}
export function createManagerOrdersClient(
  session: ManagerSession,
  getPermissions: () => readonly string[]
): ManagerOrdersClientContract {
  const { need, request } = authenticatedClient(session, getPermissions);
  return Object.freeze<ManagerOrdersClientContract>({
    async list({ page = 1, status = '' } = {}) {
      need(ORDER_PERMISSIONS.read);
      const expected = managerPage(page);
      const result = checkedManagerOrderPage(
        await request('/admin/orders?' + managerOrdersQuery({ page: expected, status }))
      );
      if (result.pagination.page !== expected) {
        failed('Order list page does not match the request.');
      }
      return result;
    },
    async detail(id) {
      need(ORDER_PERMISSIONS.read);
      const expected = managerOrderId(id);
      const order = checkedManagerOrderDetail(await request(`/admin/orders/${expected}`));
      if (order.id !== expected) failed('Order details do not match the request.');
      return order;
    },
    async transition(id, expectedCurrent, target, options = {}) {
      need(ORDER_PERMISSIONS.fulfill);
      if (nextOrderStatus(expectedCurrent) !== target) {
        failed('Refresh the order before attempting the next allowed transition.');
      }
      const expected = managerOrderId(id);
      const body = orderStatusPayload(target, options);
      const order = checkedManagerOrderDetail(
        await request(`/admin/orders/${expected}/status`, { method: 'PATCH', body })
      );
      if (order.id !== expected || ![target, 'cancelled'].includes(order.status)) {
        failed('Unconfirmed order transition response.');
      }
      // 'confirmed' may atomically cancel a pending order whose stock holds expired.
      if (order.status === 'cancelled' && target !== 'confirmed') {
        failed('Unexpected cancellation response.');
      }
      return order;
    },
    async cancel(id, reason) {
      need(ORDER_PERMISSIONS.cancel);
      const expected = managerOrderId(id);
      const order = checkedManagerOrderDetail(
        await request(`/admin/orders/${expected}/cancel`, {
          method: 'POST',
          body: cancelOrderPayload(reason),
        })
      );
      if (order.id !== expected || order.status !== 'cancelled') {
        failed('Order cancellation was not confirmed.');
      }
      return order;
    },
  });
}
export function createDeliveryClient(
  session: ManagerSession,
  getPermissions: () => readonly string[]
): DeliveryClientContract {
  const { need, request } = authenticatedClient(session, getPermissions);
  const authorize = () => need(ORDER_PERMISSIONS.delivery);
  return Object.freeze<DeliveryClientContract>({
    async queue(page = 1) {
      authorize();
      const expected = managerPage(page);
      const result = checkedDeliveryQueue(
        await request(`/admin/delivery/orders?page=${expected}&page_size=20`)
      );
      if (result.pagination.page !== expected) {
        failed('Delivery queue page does not match the request.');
      }
      return result;
    },
    async zones() {
      authorize();
      return checkedZones(await request('/admin/delivery/zones'));
    },
    async updateZone(id, changes) {
      authorize();
      const expected = managerOrderId(id);
      return checkedZoneUpdate(
        await request(`/admin/delivery/zones/${expected}`, {
          method: 'PATCH',
          body: zonePricingPayload(changes),
        }),
        expected
      );
    },
    async transition(id, current, target, options = {}) {
      authorize();
      need(ORDER_PERMISSIONS.fulfill);
      if (
        !['out_for_delivery', 'delivered'].includes(target) ||
        nextOrderStatus(current) !== target
      ) {
        failed('Refresh the queue before attempting a delivery transition.');
      }
      const expected = managerOrderId(id);
      const body = orderStatusPayload(target, options);
      const order = checkedManagerOrderDetail(
        await request(`/admin/delivery/orders/${expected}/status`, { method: 'PATCH', body })
      );
      if (order.id !== expected || order.status !== target) {
        failed('Delivery transition was not confirmed.');
      }
      return order;
    },
  });
}

/** Display helpers; the API owns amounts and status transitions. */

export function deliveryQueueSummary(
  rows: readonly DeliveryItem[]
): Readonly<{ packed: number; inTransit: number }> {
  if (!Array.isArray(rows)) throw new ManagerOrderError('Delivery queue is unavailable.');
  return Object.freeze({
    packed: rows.filter(row => row.status === 'packed').length,
    inTransit: rows.filter(row => row.status === 'out_for_delivery').length,
  });
}
export function deliveryNextStep(status: string): 'out_for_delivery' | 'delivered' | null {
  if (status === 'packed') return 'out_for_delivery';
  if (status === 'out_for_delivery') return 'delivered';
  return null;
}
export function preparedDeliveryAction(
  item: DeliveryItem,
  { confirmedCash = false, note = '' }: { confirmedCash?: boolean; note?: string } = {}
): {
  current: 'packed' | 'out_for_delivery';
  target: 'out_for_delivery' | 'delivered';
  options: { note: string; cod_cash_collected: boolean };
} {
  if (!item || !Number.isSafeInteger(item.id) || item.id < 1) {
    throw new ManagerOrderError('Select a valid delivery order.');
  }
  const target = deliveryNextStep(item.status);
  if (!target) {
    throw new ManagerOrderError('Refresh the delivery queue before changing this order.');
  }
  if (typeof note !== 'string' || note.trim().length > 500) {
    throw new ManagerOrderError('Delivery note must be 500 characters or fewer.');
  }
  if (target === 'delivered' && confirmedCash !== true) {
    throw new ManagerOrderError(
      'Confirm that the full COD cash amount has been physically collected.'
    );
  }
  return {
    current: item.status,
    target,
    options: { note: note.trim(), cod_cash_collected: target === 'delivered' },
  };
}
export function deliveryZoneChanges(
  zone: Zone,
  edit: { id: number; fee: string; threshold: string; minimum: string; active: boolean }
): ZoneChanges | null {
  if (!zone || !edit || zone.id !== edit.id) {
    throw new ManagerOrderError('Refresh the selected delivery zone.');
  }
  const changes: ZoneChanges = {};
  if (edit.fee !== zone.delivery_fee) changes.delivery_fee = edit.fee;
  if ((edit.threshold || null) !== zone.free_delivery_threshold) {
    changes.free_delivery_threshold = edit.threshold === '' ? null : edit.threshold;
  }
  if (edit.minimum !== zone.minimum_order_amount) changes.minimum_order_amount = edit.minimum;
  if (edit.active !== zone.is_active) changes.is_active = edit.active;
  if (!Object.keys(changes).length) return null;
  return zonePricingPayload(changes);
}
