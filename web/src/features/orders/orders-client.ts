import {
  isRecord,
  isArray,
  isPositiveId,
  isPage,
  isConsistentPage,
  type Page,
  isPositiveQuantity,
  isNonemptyString,
  isNullableString,
  isTimestamp,
  isMember,
} from '../../lib/wire-validation.ts';
export type OrderStatus =
  | 'pending'
  | 'confirmed'
  | 'processing'
  | 'packed'
  | 'out_for_delivery'
  | 'delivered'
  | 'cancelled'
  | 'failed_delivery';
export type PaymentStatus =
  | 'unpaid'
  | 'pending'
  | 'pending_review'
  | 'paid'
  | 'partially_paid'
  | 'failed'
  | 'cancelled'
  | 'refund_pending'
  | 'partially_refunded'
  | 'refunded';
export type OrderItem = {
  id: number;
  product_name: string;
  variant_name: string | null;
  sku: string | null;
  unit_code: string;
  package_content: string | null;
  quantity: string;
  unit_price: string;
  line_total: string;
};
export type OrderSummary = {
  id: number;
  order_number: string;
  status: OrderStatus;
  payment_method: string | null;
  payment_status: PaymentStatus;
  paid_amount: string;
  subtotal_amount: string;
  discount_amount: string;
  delivery_fee: string;
  total_amount: string;
  currency: 'BDT';
  created_at: string;
  updated_at: string;
  items: OrderItem[];
};
export type OrderEvent = {
  old_status: OrderStatus | null;
  new_status: OrderStatus;
  note: string | null;
  created_at: string;
};
export type OrderDetail = OrderSummary & {
  address_id: number | null;
  delivery_zone_id: number | null;
  recipient_name: string;
  recipient_phone: string;
  address_line1: string;
  address_line2: string | null;
  area: string | null;
  city: string;
  postal_code: string | null;
  delivery_instructions: string | null;
  customer_note: string | null;
  cancelled_at: string | null;
  status_history: OrderEvent[];
};
export type TrackingEvent = {
  previous_status: OrderStatus | null;
  status: OrderStatus;
  note: string | null;
  occurred_at: string;
};
export type OrderTracking = {
  order_id: number;
  order_number: string;
  status: OrderStatus;
  payment_method: string | null;
  payment_status: PaymentStatus;
  delivery_fee: string;
  total_amount: string;
  currency: 'BDT';
  placed_at: string;
  last_updated_at: string;
  events: TrackingEvent[];
};
export type OrderPage = Page<OrderSummary>;
type OrdersClientContract = {
  list(page?: number): Promise<OrderPage>;
  detail(orderId: number): Promise<OrderDetail>;
  tracking(orderId: number): Promise<OrderTracking>;
  cancel(orderId: number): Promise<OrderDetail>;
};
/** Customer-owned orders, immutable snapshots and backend status events.
 * Call only through the existing authenticated CustomerSession.request transport.
 * No customer ID, price, shipping fee, or order status is supplied by the browser.
 */
export class OrdersContractError extends Error {
  constructor(message: string = 'The order service returned an unexpected response.') {
    super(message);
    this.name = 'OrdersContractError';
  }
}
function fail(message?: string): never {
  throw new OrdersContractError(message);
}
const money = (x: unknown) =>
  typeof x === 'string' && /^(?:0|[1-9]\d{0,11})(?:\.\d{1,2})?$/.test(x);
const maybeTimestamp = (x: unknown) => x === null || isTimestamp(x);
const statuses = new Set([
  'pending',
  'confirmed',
  'processing',
  'packed',
  'out_for_delivery',
  'delivered',
  'cancelled',
  'failed_delivery',
]);
const paymentStatuses = new Set([
  'unpaid',
  'pending',
  'pending_review',
  'paid',
  'partially_paid',
  'failed',
  'cancelled',
  'refund_pending',
  'partially_refunded',
  'refunded',
]);
function positiveId(raw: unknown) {
  if (!isPositiveId(raw)) throw new TypeError('Choose a valid order.');
  return raw;
}
function pageNumber(raw: unknown) {
  if (!isPositiveId(raw) || raw > 1000000) {
    throw new TypeError('Choose a valid order-history page.');
  }
  return raw;
}
function checkedItem(raw: unknown): OrderItem {
  if (
    !isRecord(raw) ||
    !isPositiveId(raw.id) ||
    !isNonemptyString(raw.product_name) ||
    !isNullableString(raw.variant_name) ||
    !isNullableString(raw.sku) ||
    !isNonemptyString(raw.unit_code) ||
    !isNullableString(raw.package_content) ||
    !isPositiveQuantity(raw.quantity) ||
    !money(raw.unit_price) ||
    !money(raw.line_total)
  ) {
    fail();
  }
  return raw as OrderItem;
}
function checkedSummary(raw: unknown): OrderSummary & Record<string, unknown> {
  if (
    !isRecord(raw) ||
    !isPositiveId(raw.id) ||
    !isNonemptyString(raw.order_number) ||
    !isMember(statuses, raw.status) ||
    !isNullableString(raw.payment_method) ||
    !isMember(paymentStatuses, raw.payment_status) ||
    !money(raw.paid_amount) ||
    !money(raw.subtotal_amount) ||
    !money(raw.discount_amount) ||
    !money(raw.delivery_fee) ||
    !money(raw.total_amount) ||
    raw.currency !== 'BDT' ||
    !isTimestamp(raw.created_at) ||
    !isTimestamp(raw.updated_at) ||
    !isArray(raw.items)
  ) {
    fail();
  }
  const seen = new Set();
  for (const item of raw.items) {
    const validated = checkedItem(item);
    if (seen.has(validated.id)) fail('Duplicate order item.');
    seen.add(validated.id);
  }
  return raw as OrderSummary & Record<string, unknown>;
}
function checkedHistory(raw: unknown) {
  if (
    !isRecord(raw) ||
    !(raw.old_status === null || isMember(statuses, raw.old_status)) ||
    !isMember(statuses, raw.new_status) ||
    !isNullableString(raw.note) ||
    !isTimestamp(raw.created_at)
  ) {
    fail();
  }
}
export function checkedOrderPage(raw: unknown): OrderPage {
  if (!isRecord(raw) || !isArray(raw.data) || !isRecord(raw.pagination)) fail();
  if (!isPage(raw) || !isConsistentPage(raw)) fail('Order pagination metadata is invalid.');
  const ids = new Set();
  for (const order of raw.data) {
    const validated = checkedSummary(order);
    if (ids.has(validated.id)) fail('Duplicate order.');
    ids.add(validated.id);
  }
  return raw as OrderPage;
}
export function checkedOrderDetail(raw: unknown): OrderDetail {
  if (!isRecord(raw) || !isRecord(raw.data)) fail();
  const order = checkedSummary(raw.data);
  if (
    !(order.address_id === null || isPositiveId(order.address_id)) ||
    !(order.delivery_zone_id === null || isPositiveId(order.delivery_zone_id)) ||
    !isNonemptyString(order.recipient_name) ||
    !isNonemptyString(order.recipient_phone) ||
    !isNonemptyString(order.address_line1) ||
    !isNullableString(order.address_line2) ||
    !isNullableString(order.area) ||
    !isNonemptyString(order.city) ||
    !isNullableString(order.postal_code) ||
    !isNullableString(order.delivery_instructions) ||
    !isNullableString(order.customer_note) ||
    !maybeTimestamp(order.cancelled_at) ||
    !isArray(order.status_history)
  ) {
    fail();
  }
  for (const event of order.status_history) checkedHistory(event);
  return order as OrderDetail;
}
export function checkedTracking(raw: unknown): OrderTracking {
  if (!isRecord(raw) || !isRecord(raw.data)) fail();
  const track = raw.data;
  if (
    !isPositiveId(track.order_id) ||
    !isNonemptyString(track.order_number) ||
    !isMember(statuses, track.status) ||
    !isNullableString(track.payment_method) ||
    !isMember(paymentStatuses, track.payment_status) ||
    !money(track.delivery_fee) ||
    !money(track.total_amount) ||
    track.currency !== 'BDT' ||
    !isTimestamp(track.placed_at) ||
    !isTimestamp(track.last_updated_at) ||
    !isArray(track.events)
  ) {
    fail();
  }
  for (const event of track.events) {
    if (
      !isRecord(event) ||
      !(event.previous_status === null || isMember(statuses, event.previous_status)) ||
      !isMember(statuses, event.status) ||
      !isNullableString(event.note) ||
      !isTimestamp(event.occurred_at)
    ) {
      fail();
    }
  }
  return track as OrderTracking;
}
export function checkedTrackingForOrder(
  tracking: OrderTracking,
  order: OrderDetail
): OrderTracking {
  if (
    tracking.order_id !== order.id ||
    tracking.order_number !== order.order_number ||
    tracking.currency !== order.currency ||
    tracking.total_amount !== order.total_amount ||
    tracking.delivery_fee !== order.delivery_fee
  ) {
    fail('Tracking data does not match the selected order.');
  }
  // Do not require identical status: a manager may transition the order between GETs.
  return tracking;
}
export function orderStatusLabel(status: OrderStatus): string {
  const labels = {
    pending: 'Pending',
    confirmed: 'Confirmed',
    processing: 'Processing',
    packed: 'Packed',
    out_for_delivery: 'Out for delivery',
    delivered: 'Delivered',
    cancelled: 'Cancelled',
    failed_delivery: 'Failed delivery',
  };
  return labels[status as keyof typeof labels] ?? 'Status unavailable';
}
export function formatOrderDate(date: string): string {
  return isTimestamp(date) ? new Date(date).toLocaleString('en-BD') : 'Date unavailable';
}
export function canRequestCancellation(order: OrderDetail | null): boolean {
  return order?.status === 'pending';
}
export function createOrdersClient(
  request: (path: string, options?: { method?: string }) => Promise<unknown>
): OrdersClientContract {
  if (typeof request !== 'function') {
    throw new TypeError('An authenticated customer request is required.');
  }
  const base = '/customers/me/orders';
  return Object.freeze<OrdersClientContract>({
    async list(page = 1) {
      const result = checkedOrderPage(
        await request(`${base}?page=${pageNumber(page)}&page_size=10`)
      );
      if (result.pagination.page !== page) fail('Order page does not match the requested page.');
      return result;
    },
    async detail(orderId) {
      const id = positiveId(orderId);
      const result = checkedOrderDetail(await request(`${base}/${id}`));
      if (result.id !== id) fail('Order details do not match the requested order.');
      return result;
    },
    async tracking(orderId) {
      const id = positiveId(orderId);
      const result = checkedTracking(await request(`${base}/${id}/tracking`));
      if (result.order_id !== id) fail('Order tracking does not match the requested order.');
      return result;
    },
    async cancel(orderId) {
      const id = positiveId(orderId);
      const result = checkedOrderDetail(await request(`${base}/${id}/cancel`, { method: 'POST' }));
      if (result.id !== id) fail('Cancellation response does not match the requested order.');
      // Never invent a cancelled status; require the backend's confirmed result.
      if (result.status !== 'cancelled') {
        fail('The server has not confirmed cancellation. Refresh the order.');
      }
      return result;
    },
  });
}
