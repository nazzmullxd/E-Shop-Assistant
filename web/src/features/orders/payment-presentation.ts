import type { PaymentStatus } from './orders-client.ts';
export type BadgeTone = 'neutral' | 'success' | 'warning' | 'danger' | 'info';
/** Display labels; these helpers never change payment status or checkout totals. */
const PAYMENT_TONES = Object.freeze({
  unpaid: 'warning',
  pending: 'warning',
  pending_review: 'warning',
  paid: 'success',
  partially_paid: 'warning',
  failed: 'danger',
  cancelled: 'neutral',
  refund_pending: 'warning',
  partially_refunded: 'warning',
  refunded: 'neutral',
});
const PAYMENT_LABELS = Object.freeze({
  unpaid: 'Unpaid',
  pending: 'Pending',
  pending_review: 'Pending review',
  paid: 'Paid',
  partially_paid: 'Partially paid',
  failed: 'Failed',
  cancelled: 'Cancelled',
  refund_pending: 'Refund pending',
  partially_refunded: 'Partially refunded',
  refunded: 'Refunded',
});
export { orderTone as orderStatusTone } from './order-presentation.ts';
export function paymentStatusTone(status: PaymentStatus): BadgeTone {
  return PAYMENT_TONES[status] ?? 'neutral';
}
export function paymentStatusLabel(status: PaymentStatus): string {
  return PAYMENT_LABELS[status] ?? 'Unknown';
}
export function paymentMethodLabel(method: string | null): string {
  return method === 'cod' ? 'Cash on delivery' : method || 'Not specified';
}
