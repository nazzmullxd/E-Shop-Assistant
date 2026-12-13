'use client';

import Link from 'next/link';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useCustomerAuth } from '@/features/auth/auth-provider';
import { ApiError } from '@/features/auth/customer-session.ts';
import {
  canRequestCancellation,
  checkedTrackingForOrder,
  createOrdersClient,
  formatOrderDate,
  orderStatusLabel,
} from './orders-client.ts';
import type { OrderDetail, OrderTracking } from './orders-client.ts';
import { Notice } from '@/components/states';
import { ConfirmationDialog } from '@/components/focused-dialog';
import { CustomerAccountLayout } from '@/features/account/customer-account-layout';
import {
  OrderStatusBadge,
  PaymentStatusBadge,
  OrderSkeleton,
  OrderTimeline,
  OrderItems,
  OrderReceipt,
  OrderDeliveryAddress,
} from './order-components';
import {
  trackingEvents,
  trackingDisagrees,
  cancellationBlocked,
  paymentMethodLabel,
  paymentLabel,
} from './order-presentation.ts';

function missing(e: unknown) {
  return e instanceof ApiError && (e.status === 403 || e.status === 404);
}
function message(e: unknown) {
  return e instanceof Error ? e.message : 'The order request could not be completed.';
}

export function OrderDetailPanel({ orderId }: { orderId: number }) {
  const { session, user } = useCustomerAuth();
  const client = useMemo(() => createOrdersClient(session.request), [session]);
  const [owned, setOwned] = useState<{ ownerId: number; order: OrderDetail } | null>(null);
  const [tracking, setTracking] = useState<OrderTracking | null>(null);
  const [trackingWarning, setTrackingWarning] = useState('');
  const [loadError, setLoadError] = useState('');
  const [actionError, setActionError] = useState('');
  const [notice, setNotice] = useState('');
  const [notFound, setNotFound] = useState(false);
  const [loading, setLoading] = useState(true);
  const [pending, setPending] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const uncertainRef = useRef(false);
  const busy = useRef(false);
  const mounted = useRef(false);
  const version = useRef(0);
  const refresh = useCallback(
    async (preserve = false) => {
      const current = ++version.current;
      setLoading(true);
      setLoadError('');
      setNotFound(false);
      setTracking(null);
      setTrackingWarning('');
      if (!preserve) setOwned(null);
      try {
        // Read the owner-scoped detail first. Never look up tracking for an unauthorized ID.
        const order = await client.detail(orderId);
        if (!mounted.current || current !== version.current || !user) return;
        setOwned({ ownerId: user.id, order });
        if (uncertainRef.current) {
          uncertainRef.current = false;
          setUncertain(false);
          setActionError('');
          setNotice(
            `Latest order status: ${orderStatusLabel(order.status)}. Review it before taking another action.`
          );
        }
        try {
          const response = await client.tracking(orderId);
          const track = checkedTrackingForOrder(response, order);
          if (mounted.current && current === version.current) {
            setTracking(track);
            setTrackingWarning('');
          }
        } catch (e) {
          if (mounted.current && current === version.current) {
            setTracking(null);
            setTrackingWarning(
              `Live tracking could not be confirmed. ${message(e)} Showing the order's saved status history instead.`
            );
          }
        }
      } catch (e) {
        if (!mounted.current || current !== version.current) return;
        setTracking(null);
        setTrackingWarning('');
        if (missing(e)) {
          setOwned(null);
          setNotFound(true);
        } else {
          if (e instanceof ApiError && e.status === 401) setOwned(null);
          setLoadError(message(e));
        }
      } finally {
        if (mounted.current && current === version.current) setLoading(false);
      }
    },
    [client, orderId, user]
  );
  /* eslint-disable react-hooks/set-state-in-effect -- Start the owned-order request and invalidate it when the resource changes. */
  useEffect(() => {
    mounted.current = true;
    void refresh();
    return () => {
      mounted.current = false;
      version.current += 1;
    };
  }, [refresh]);
  /* eslint-enable react-hooks/set-state-in-effect */
  useEffect(() => {
    const refreshWhenVisible = () => {
      if (!document.hidden && !busy.current && !confirmOpen) void refresh(true);
    };
    window.addEventListener('focus', refreshWhenVisible);
    return () => window.removeEventListener('focus', refreshWhenVisible);
  }, [refresh, confirmOpen]);
  const order = owned?.ownerId === user?.id && owned?.order.id === orderId ? owned.order : null;
  const disagrees = order ? trackingDisagrees(order, tracking) : false;
  const blocked = cancellationBlocked({
    pending,
    loading,
    uncertain,
    stale: Boolean(loadError),
    disagrees,
  });
  const cancel = async () => {
    if (
      busy.current ||
      loading ||
      uncertainRef.current ||
      !order ||
      blocked ||
      !canRequestCancellation(order) ||
      !confirmOpen
    ) {
      return;
    }
    busy.current = true;
    version.current += 1;
    setPending(true);
    setActionError('');
    setNotice('');
    try {
      const confirmed = await client.cancel(order.id);
      // Only the backend response confirms a cancellation; never mutate status optimistically.
      if (mounted.current && user) {
        setOwned({ ownerId: user.id, order: confirmed });
        setTracking(null);
        setTrackingWarning('Tracking is being refreshed after cancellation.');
        setNotice('The server confirmed that your pending order was cancelled.');
        await refresh(true);
      }
    } catch (e) {
      if (mounted.current) {
        if (missing(e)) {
          setOwned(null);
          setTracking(null);
          setNotFound(true);
        } else if (e instanceof ApiError && e.status === 401) {
          setOwned(null);
          setTracking(null);
          setLoadError('Your session could not be confirmed. Sign in again to view this order.');
        } else if (e instanceof ApiError && (e.status === 400 || e.status === 422)) {
          setActionError(`Cancellation was rejected. ${message(e)}`);
        } else {
          uncertainRef.current = true;
          setUncertain(true);
          setActionError(
            `Cancellation was not confirmed. ${message(e)} Refresh the order to check its latest status before retrying.`
          );
        }
      }
    } finally {
      busy.current = false;
      if (mounted.current) {
        setPending(false);
        setConfirmOpen(false);
        requestAnimationFrame(() => {
          if (mounted.current) document.getElementById('ss-account-title')?.focus();
        });
      }
    }
  };
  const chronological = order ? trackingEvents(order, tracking) : [];
  return (
    <CustomerAccountLayout
      active="orders"
      eyebrow="Order tracking"
      title={order?.order_number || 'Order details'}
      description={
        order
          ? `Placed ${formatOrderDate(order.created_at)}`
          : 'Review your order and delivery updates.'
      }
      actions={
        <Link href="/orders" className="ss-account-secondary">
          ← All orders
        </Link>
      }
    >
      {notFound ? (
        <section className="ss-order-card ss-order-empty">
          <h2>Order not available</h2>
          <p>This order is unavailable for your account or no longer exists.</p>
          <Link className="ss-account-primary" href="/orders">
            My orders
          </Link>
        </section>
      ) : null}
      {!notFound && loadError ? (
        <Notice tone="danger">
          Unable to retrieve the latest order details. {loadError}{' '}
          <button
            className="ss-order-inline-action"
            type="button"
            disabled={loading || pending}
            onClick={() => void refresh(true)}
          >
            Retry
          </button>
        </Notice>
      ) : null}
      {loading && !order && !loadError && !notFound ? <OrderSkeleton detail /> : null}
      {order && !notFound ? (
        <>
          {actionError ? <Notice tone="danger">{actionError}</Notice> : null}
          {uncertain ? (
            <Notice tone="warning">
              Cancellation is blocked until the latest order status is retrieved.
            </Notice>
          ) : null}
          {notice ? <Notice tone="success">{notice}</Notice> : null}
          {trackingWarning ? <Notice tone="warning">{trackingWarning}</Notice> : null}
          {disagrees ? (
            <Notice tone="warning">
              Order details and tracking changed between requests. Tracking reports{' '}
              {tracking
                ? `${orderStatusLabel(tracking.status)} · ${paymentLabel(tracking.payment_status)}`
                : 'an unavailable status'}
              . Refresh for synchronized details before taking action.
            </Notice>
          ) : null}
          {loading || loadError ? (
            <p className="ss-order-muted" role="status">
              {loading ? 'Refreshing order details.' : 'Refresh failed.'} Showing retrieved details;
              updates may not yet be reflected.
            </p>
          ) : null}
          <section
            className="ss-order-card ss-order-overview"
            aria-labelledby="ss-order-status-title"
          >
            <div>
              <h2 id="ss-order-status-title">Order status</h2>
              <OrderStatusBadge status={order.status} />
              <p className="ss-order-muted">
                Order last updated{' '}
                <time dateTime={order.updated_at}>{formatOrderDate(order.updated_at)}</time>
              </p>
            </div>
            <div>
              <h2>Payment</h2>
              <PaymentStatusBadge status={order.payment_status} />
              <p className="ss-order-muted">{paymentMethodLabel(order.payment_method)}</p>
            </div>
            <button
              type="button"
              className="ss-account-secondary"
              disabled={pending || loading}
              onClick={() => void refresh(true)}
            >
              {loading ? 'Refreshing…' : 'Refresh status'}
            </button>
          </section>
          <div className="ss-order-detail-grid">
            <div className="ss-order-column">
              <OrderTimeline events={chronological} live={Boolean(tracking)} />
              <OrderItems order={order} />
            </div>
            <aside className="ss-order-column" aria-label="Receipt and delivery">
              <OrderReceipt order={order} />
              <OrderDeliveryAddress order={order} />
            </aside>
          </div>
          {order.cancelled_at ? (
            <p className="ss-order-muted">
              Cancelled{' '}
              <time dateTime={order.cancelled_at}>{formatOrderDate(order.cancelled_at)}</time>
            </p>
          ) : null}
          {canRequestCancellation(order) ? (
            <section className="ss-order-card ss-order-cancellation">
              <div>
                <h2>Need to cancel?</h2>
                <p className="ss-order-muted" id="ss-cancel-help">
                  {blocked
                    ? 'Wait for a confirmed, current order status before cancelling.'
                    : 'Only pending orders can be cancelled. Cancellation cannot be undone.'}
                </p>
              </div>
              <button
                type="button"
                className="ss-order-danger"
                aria-describedby="ss-cancel-help"
                disabled={pending || loading || uncertain || blocked}
                onClick={() => setConfirmOpen(true)}
              >
                {pending ? 'Confirming with server…' : 'Cancel pending order'}
              </button>
            </section>
          ) : null}
          {confirmOpen && (pending || (!blocked && canRequestCancellation(order))) ? (
            <ConfirmationDialog
              title={`Cancel ${order.order_number}?`}
              description="This action cannot be undone. The order will only be shown as cancelled after the server confirms it."
              confirmText="Cancel order"
              intent="danger"
              busy={pending}
              onCancel={() => setConfirmOpen(false)}
              onConfirm={() => void cancel()}
            />
          ) : null}
        </>
      ) : null}
    </CustomerAccountLayout>
  );
}
