import type { OrderStatus, PaymentStatus, OrderDetail, TrackingEvent } from './orders-client.ts';
import { formatOrderDate, orderStatusLabel } from './orders-client.ts';
import { orderTone, paymentTone, paymentLabel, paymentMethodLabel } from './order-presentation.ts';
import { formatPrice } from '@/features/catalog/catalog-client.ts';
import { formatCartQuantity } from '@/features/cart/cart-client.ts';

export function OrderStatusBadge({ status }: { status: OrderStatus }) {
  return (
    <span className={`ss-order-badge is-${orderTone(status)}`}>
      <span aria-hidden="true" className="ss-order-dot" />
      {orderStatusLabel(status)}
    </span>
  );
}
export function PaymentStatusBadge({ status }: { status: PaymentStatus }) {
  return <span className={`ss-order-badge is-${paymentTone(status)}`}>{paymentLabel(status)}</span>;
}
export function OrderSkeleton({ detail = false }: { detail?: boolean }) {
  return (
    <div className="ss-order-skeletons" aria-busy="true">
      <p role="status" className="ss-order-muted">
        {detail ? 'Loading order details…' : 'Loading your orders…'}
      </p>
      {Array.from({ length: detail ? 2 : 3 }, (_, i) => (
        <div className="ss-order-card ss-order-skeleton" key={i} aria-hidden="true">
          <i />
          <i />
          <i />
        </div>
      ))}
    </div>
  );
}
export function OrderTimeline({ events, live }: { events: TrackingEvent[]; live: boolean }) {
  return (
    <section className="ss-order-card" aria-labelledby="ss-tracking-title">
      <h2 id="ss-tracking-title">Tracking history</h2>
      <p className="ss-order-muted">
        {live
          ? 'Updates recorded by the delivery system.'
          : 'Status history saved with this order.'}
      </p>
      {events.length ? (
        <ol className="ss-order-timeline" aria-label="Order status timeline">
          {events.map((event, index) => (
            <li key={`${event.occurred_at}-${index}`}>
              <span className="ss-order-timeline-marker" aria-hidden="true" />
              <div>
                <strong>{orderStatusLabel(event.status)}</strong>
                {index === events.length - 1 ? (
                  <span className="ss-order-latest">Latest recorded event</span>
                ) : null}
                <time dateTime={event.occurred_at}>{formatOrderDate(event.occurred_at)}</time>
                {event.note ? <p>{event.note}</p> : null}
              </div>
            </li>
          ))}
        </ol>
      ) : (
        <p className="ss-order-muted">No status transitions were returned.</p>
      )}
      <p className="ss-order-footnote">
        Only recorded events are shown. Refresh to check for updates.
      </p>
    </section>
  );
}
export function OrderItems({ order }: { order: OrderDetail }) {
  return (
    <section className="ss-order-card" aria-labelledby="ss-items-title">
      <h2 id="ss-items-title">
        Items ordered <span className="ss-order-count">{order.items.length}</span>
      </h2>
      {order.items.length ? (
        <ul className="ss-order-items">
          {order.items.map(item => (
            <li key={item.id}>
              <div>
                <strong>{item.product_name}</strong>
                {item.variant_name ? <p>{item.variant_name}</p> : null}
                <p>
                  {formatCartQuantity(item.quantity)} {item.unit_code} ·{' '}
                  {formatPrice(item.unit_price, order.currency)} per unit
                </p>
                {item.package_content ? <p>{item.package_content}</p> : null}
                {item.sku ? <p>SKU: {item.sku}</p> : null}
              </div>
              <strong className="ss-order-amount">
                {formatPrice(item.line_total, order.currency)}
              </strong>
            </li>
          ))}
        </ul>
      ) : (
        <p className="ss-order-muted">No order items were returned.</p>
      )}
    </section>
  );
}
export function OrderReceipt({ order }: { order: OrderDetail }) {
  return (
    <section className="ss-order-card" aria-labelledby="ss-receipt-title">
      <h2 id="ss-receipt-title">Order summary</h2>
      <dl className="ss-order-receipt">
        <div>
          <dt>Merchandise subtotal</dt>
          <dd>{formatPrice(order.subtotal_amount, order.currency)}</dd>
        </div>
        <div>
          <dt>Discount</dt>
          <dd>{formatPrice(order.discount_amount, order.currency)}</dd>
        </div>
        <div>
          <dt>Delivery fee</dt>
          <dd>{formatPrice(order.delivery_fee, order.currency)}</dd>
        </div>
        <div className="ss-order-total">
          <dt>Order total</dt>
          <dd>{formatPrice(order.total_amount, order.currency)}</dd>
        </div>
        <div>
          <dt>Paid amount</dt>
          <dd>{formatPrice(order.paid_amount, order.currency)}</dd>
        </div>
      </dl>
      <p className="ss-order-muted">{paymentMethodLabel(order.payment_method)}</p>
      <PaymentStatusBadge status={order.payment_status} />
      <p className="ss-order-footnote">Prices and fees are saved from the original order.</p>
    </section>
  );
}
export function OrderDeliveryAddress({ order }: { order: OrderDetail }) {
  return (
    <section className="ss-order-card" aria-labelledby="ss-address-title">
      <h2 id="ss-address-title">Delivery address</h2>
      <address>
        <strong>{order.recipient_name}</strong>
        <p>{order.recipient_phone}</p>
        <p>
          {[order.address_line1, order.address_line2, order.area, order.city, order.postal_code]
            .filter(Boolean)
            .join(', ')}
        </p>
      </address>
      {order.delivery_instructions ? (
        <p className="ss-order-note">
          <strong>Delivery instructions</strong>
          {order.delivery_instructions}
        </p>
      ) : null}
      {order.customer_note ? (
        <p className="ss-order-note">
          <strong>Your order note</strong>
          {order.customer_note}
        </p>
      ) : null}
      <p className="ss-order-footnote">Address saved when this order was placed.</p>
    </section>
  );
}
