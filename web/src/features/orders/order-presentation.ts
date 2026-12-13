import type {
  OrderStatus,
  PaymentStatus,
  OrderDetail,
  OrderTracking,
  TrackingEvent,
} from './orders-client.ts';
type Tone = 'neutral' | 'warning' | 'info' | 'success' | 'danger';
/** Presentation only. Never infer a transition, delivery estimate, or payment from an order status. */
const orderTones: Record<OrderStatus, Tone> = {
  pending: 'warning',
  confirmed: 'info',
  processing: 'info',
  packed: 'info',
  out_for_delivery: 'info',
  delivered: 'success',
  cancelled: 'neutral',
  failed_delivery: 'danger',
};
const paymentTones: Record<PaymentStatus, Tone> = {
  unpaid: 'warning',
  pending: 'warning',
  pending_review: 'warning',
  paid: 'success',
  partially_paid: 'warning',
  failed: 'danger',
  cancelled: 'neutral',
  refund_pending: 'warning',
  partially_refunded: 'info',
  refunded: 'info',
};
const paymentLabels = {
  unpaid: 'Unpaid',
  pending: 'Payment pending',
  pending_review: 'Payment under review',
  paid: 'Paid',
  partially_paid: 'Partially paid',
  failed: 'Payment failed',
  cancelled: 'Payment cancelled',
  refund_pending: 'Refund pending',
  partially_refunded: 'Partially refunded',
  refunded: 'Refunded',
};
export function orderTone(status: OrderStatus): Tone {
  return orderTones[status] ?? 'neutral';
}
export function paymentTone(status: PaymentStatus): Tone {
  return paymentTones[status] ?? 'neutral';
}
export function paymentLabel(status: PaymentStatus): string {
  return paymentLabels[status] ?? 'Payment status unavailable';
}
export function paymentMethodLabel(method: string | null): string {
  return method?.toLowerCase() === 'cod' ? 'Cash on delivery' : method || 'Not recorded';
}
export function trackingEvents(
  order: OrderDetail,
  tracking: OrderTracking | null
): TrackingEvent[] {
  const events = tracking
    ? tracking.events
    : order.status_history.map(event => ({
        previous_status: event.old_status,
        status: event.new_status,
        note: event.note,
        occurred_at: event.created_at,
      }));
  return [...events].sort((a, b) => Date.parse(a.occurred_at) - Date.parse(b.occurred_at));
}
export function trackingDisagrees(order: OrderDetail, tracking: OrderTracking | null): boolean {
  return Boolean(
    tracking &&
      (tracking.status !== order.status ||
        tracking.payment_status !== order.payment_status ||
        tracking.payment_method !== order.payment_method)
  );
}
export function cancellationBlocked({
  pending,
  loading,
  uncertain,
  stale,
  disagrees,
}: {
  pending: boolean;
  loading: boolean;
  uncertain: boolean;
  stale: boolean;
  disagrees: boolean;
}): boolean {
  return pending || loading || uncertain || stale || disagrees;
}
