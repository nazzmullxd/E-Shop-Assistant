'use client';

import Link from 'next/link';
import { useCallback, useEffect, useMemo } from 'react';
import { useSearchParams } from 'next/navigation';
import { useCustomerAuth } from '@/features/auth/auth-provider';
import { formatPrice } from '@/features/catalog/catalog-client.ts';
import { createOrdersClient, formatOrderDate } from './orders-client.ts';
import type { OrderPage } from './orders-client.ts';
import { Notice } from '@/components/states';
import { CustomerAccountLayout } from '@/features/account/customer-account-layout';
import { OrderStatusBadge, PaymentStatusBadge, OrderSkeleton } from './order-components';
import { paymentMethodLabel } from './order-presentation.ts';
import { useResource } from '@/lib/use-resource';
import { resourceScope } from '@/lib/resource-state.ts';
import { Pagination } from '@/components/pagination';

function safePage(raw: string | null) {
  if (!raw || !/^[1-9]\d{0,6}$/.test(raw)) return 1;
  const value = Number(raw);
  return Number.isSafeInteger(value) && value <= 1000000 ? value : 1;
}
function message(error: unknown) {
  return error instanceof Error ? error.message : 'Could not retrieve your orders.';
}

export function OrdersPanel() {
  const { session, user } = useCustomerAuth();
  const search = useSearchParams();
  const page = safePage(search.get('page'));
  const client = useMemo(() => createOrdersClient(session.request), [session]);
  const scope = resourceScope(user?.id, page);
  const load = useCallback(() => client.list(page), [client, page]);
  const { data, loading, error, refresh } = useResource<OrderPage>({
    scope,
    enabled: !!user,
    load,
    describeError: message,
  });
  useEffect(() => {
    const onFocus = () => {
      if (!document.hidden) refresh();
    };
    window.addEventListener('focus', onFocus);
    return () => window.removeEventListener('focus', onFocus);
  }, [refresh]);
  return (
    <CustomerAccountLayout
      active="orders"
      title="My orders"
      description="Review your purchases, payment status and delivery updates."
      actions={
        <Link href="/products" className="ss-account-primary">
          Browse products <span aria-hidden="true">→</span>
        </Link>
      }
    >
      <div className="ss-order-list-heading">
        <div>
          <h2>Order history</h2>
          <p>
            {data
              ? `${data.pagination.total_items} ${data.pagination.total_items === 1 ? 'order' : 'orders'}`
              : 'Your orders appear here after checkout.'}
          </p>
        </div>
        <button type="button" className="ss-account-secondary" disabled={loading} onClick={refresh}>
          {loading ? 'Refreshing…' : 'Refresh orders'}
        </button>
      </div>
      {error ? (
        <Notice tone="danger">
          Unable to load order history. {error}{' '}
          <button
            className="ss-order-inline-action"
            type="button"
            disabled={loading}
            onClick={refresh}
          >
            Retry orders
          </button>
        </Notice>
      ) : null}
      {data && (loading || error) ? (
        <p role="status" className="ss-order-muted">
          {loading ? 'Refreshing order history.' : 'Refresh failed.'} Showing previously retrieved
          orders; status may be out of date.
        </p>
      ) : null}
      {loading && !data ? <OrderSkeleton /> : null}
      {!loading && !error && data && data.data.length === 0 ? (
        <section className="ss-order-card ss-order-empty">
          <h2>{data.pagination.total_items === 0 ? 'No orders yet' : 'No orders on this page'}</h2>
          <p>
            {data.pagination.total_items === 0
              ? 'After you place an order, it will appear here.'
              : 'Return to the first page to see your orders.'}
          </p>
          <Link
            className="ss-account-primary"
            href={data.pagination.total_items === 0 ? '/products' : '/orders?page=1'}
          >
            {data.pagination.total_items === 0 ? 'Browse products' : 'First page'}
          </Link>
        </section>
      ) : null}
      {data && data.data.length > 0 ? (
        <>
          <ul className="ss-order-list" aria-label="Your orders">
            {data.data.map(order => (
              <li key={order.id}>
                <article className="ss-order-card ss-order-list-card">
                  <div className="ss-order-list-main">
                    <h3>{order.order_number}</h3>
                    <time dateTime={order.created_at}>{formatOrderDate(order.created_at)}</time>
                    <p>
                      {order.items.length} {order.items.length === 1 ? 'item line' : 'item lines'}
                    </p>
                  </div>
                  <div className="ss-order-list-status">
                    <OrderStatusBadge status={order.status} />
                    <PaymentStatusBadge status={order.payment_status} />
                    <span className="ss-order-muted">
                      {paymentMethodLabel(order.payment_method)}
                    </span>
                  </div>
                  <div className="ss-order-list-total">
                    <span>Order total</span>
                    <strong>{formatPrice(order.total_amount, order.currency)}</strong>
                  </div>
                  <Link
                    href={`/orders/${order.id}`}
                    className="ss-account-secondary"
                    aria-label={`Details and tracking for ${order.order_number}`}
                  >
                    Details &amp; tracking <span aria-hidden="true">→</span>
                  </Link>
                </article>
              </li>
            ))}
          </ul>
          <Pagination
            path="/orders"
            page={data.pagination.page}
            hasPrevious={data.pagination.has_previous}
            hasNext={data.pagination.has_next}
            totalItems={data.pagination.total_items}
          />
        </>
      ) : null}
    </CustomerAccountLayout>
  );
}
