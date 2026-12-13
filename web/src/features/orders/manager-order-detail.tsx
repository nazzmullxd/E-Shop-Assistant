'use client';
import { TableButton } from '@/components/table-button';

import Link from 'next/link';
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { useManagerAuth } from '@/features/auth/manager-auth-provider';
import { canManage } from '@/features/workspace/workspace-access.ts';
import { ManagerIcon } from '@/features/workspace/manager-icons';
import { DataTable, StatusBadge, TableMessage, type DataColumn } from '@/components/admin-table';
import { FocusedDialog } from '@/components/focused-dialog';
import { Notice } from '@/components/states';
import { formatOrderDate, orderStatusLabel, type OrderItem } from './orders-client.ts';
import {
  orderStatusTone,
  paymentStatusTone,
  paymentStatusLabel,
  paymentMethodLabel,
} from './payment-presentation.ts';
import {
  createManagerOrdersClient,
  ORDER_PERMISSIONS,
  nextOrderStatus,
  managerErrorMessage,
  type ManagerOrderDetail,
} from './order-delivery-client.ts';

type PendingAction = 'transition' | 'cancel' | null;
const itemColumns: DataColumn<OrderItem>[] = [
  {
    key: 'item',
    title: 'Item',
    render: item => (
      <div className="ss-order-item-cell">
        <strong>
          {item.product_name}
          {item.variant_name ? ` — ${item.variant_name}` : ''}
        </strong>
        <small>
          {item.sku ? `SKU ${item.sku}` : 'Saved product snapshot'}
          {item.package_content ? ` · ${item.package_content}` : ''}
        </small>
      </div>
    ),
  },
  {
    key: 'quantity',
    title: 'Quantity',
    render: item => (
      <span className="ss-order-subtle">
        {item.quantity} {item.unit_code}
      </span>
    ),
  },
  {
    key: 'price',
    title: 'Unit price',
    align: 'end',
    render: item => <span className="ss-order-money">{item.unit_price}</span>,
  },
  {
    key: 'total',
    title: 'Line total',
    align: 'end',
    render: item => <strong className="ss-order-money">{item.line_total}</strong>,
  },
];
export function ManagerOrderDetailPanel({ orderId }: { orderId: number }) {
  const { user, status, permissions, session } = useManagerAuth();
  const rights = permissions.join('|');
  const userId = user?.id;
  const canRead = canManage(user, permissions, ORDER_PERMISSIONS.read);
  const canFulfill = canManage(user, permissions, ORDER_PERMISSIONS.fulfill);
  const canCancel = canManage(user, permissions, ORDER_PERMISSIONS.cancel);
  const [owned, setOwned] = useState<{ userId: number; order: ManagerOrderDetail } | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [actionError, setActionError] = useState('');
  const [success, setSuccess] = useState('');
  const [unconfirmed, setUnconfirmed] = useState(false);
  const [action, setAction] = useState<PendingAction>(null);
  const [note, setNote] = useState('');
  const [cash, setCash] = useState(false);
  const [cancelReason, setCancelReason] = useState('');
  const seq = useRef(0);
  const inFlight = useRef(false);
  const load = useCallback(async (): Promise<boolean> => {
    const requestId = ++seq.current;
    setLoading(true);
    setLoadError('');
    setOwned(null);
    try {
      const api = createManagerOrdersClient(session, () => session.snapshot().permissions);
      const order = await api.detail(orderId);
      if (seq.current === requestId && userId) {
        setOwned({ userId, order });
        return true;
      }
    } catch (error) {
      if (seq.current === requestId) setLoadError(managerErrorMessage(error));
    } finally {
      if (seq.current === requestId) setLoading(false);
    }
    return false;
  }, [orderId, session, userId]);
  /* eslint-disable react-hooks/set-state-in-effect -- Load the owned management resource after identity and permission changes. */
  useEffect(() => {
    if (status === 'authenticated' && canRead) {
      void load();
    } else {
      seq.current += 1;
      setOwned(null);
      setAction(null);
      setUnconfirmed(false);
    }
    return () => {
      seq.current += 1;
    };
  }, [status, rights, canRead, load]);
  /* eslint-enable react-hooks/set-state-in-effect */
  const order = owned && owned.userId === user?.id ? owned.order : null;
  const refresh = async () => {
    if (inFlight.current || loading) return;
    setAction(null);
    setActionError('');
    setSuccess('');
    // An uncertain mutation must remain locked until a successful authoritative refetch.
    const verified = await load();
    if (verified) setUnconfirmed(false);
  };
  const openAction = (choice: PendingAction) => {
    if (!order || loading || busy || unconfirmed) return;
    if (choice === 'transition' && (!canFulfill || !nextOrderStatus(order.status))) return;
    if (choice === 'cancel' && (!canCancel || order.status !== 'pending')) return;
    setNote('');
    setCash(false);
    setCancelReason('');
    setActionError('');
    setSuccess('');
    setAction(choice);
  };
  async function submitAction(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (inFlight.current || busy || loading || unconfirmed || !order || !action) return;
    const selected = action;
    const target = nextOrderStatus(order.status);
    if (selected === 'transition' && (!canFulfill || !target)) return;
    if (selected === 'cancel' && (!canCancel || order.status !== 'pending')) return;
    if (selected === 'transition' && target === 'delivered' && !cash) {
      setActionError('Confirm physical COD cash collection before marking delivered.');
      return;
    }
    if (
      selected === 'cancel' &&
      (cancelReason.trim().length < 3 || cancelReason.trim().length > 500)
    ) {
      setActionError('Enter a cancellation reason between 3 and 500 characters.');
      return;
    }
    inFlight.current = true;
    setBusy(true);
    setActionError('');
    setSuccess('');
    try {
      const client = createManagerOrdersClient(session, () => session.snapshot().permissions);
      const result =
        selected === 'cancel'
          ? await client.cancel(order.id, cancelReason)
          : await client.transition(order.id, order.status, target!, {
              note,
              cod_cash_collected: target === 'delivered' ? cash : false,
            });
      setOwned(user ? { userId: user.id, order: result } : null);
      setAction(null);
      setSuccess(
        selected === 'cancel'
          ? 'FastAPI confirmed the cancellation.'
          : result.status === 'cancelled'
            ? 'FastAPI cancelled the order because its inventory reservation expired.'
            : 'FastAPI confirmed the fulfillment transition.'
      );
    } catch (error) {
      // Network timeouts and conflicts may occur after the server commits the write.
      setUnconfirmed(true);
      setAction(null);
      setActionError(
        `${managerErrorMessage(error)} The operation may have committed. Refresh the order and inspect its status history before another action.`
      );
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }
  if (status !== 'authenticated' || !canRead) return null;
  const next = order ? nextOrderStatus(order.status) : null;
  const events = order
    ? [...order.status_history].sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at))
    : [];
  return (
    <div className="ss-orders ss-order-detail">
      <div className="ss-order-page-head">
        <div>
          <Link className="ss-order-back" href="/manager/orders">
            ← All orders
          </Link>
          <span className="ss-manager-eyebrow">ORDER DETAILS</span>
          <h1>{order?.order_number || `Order #${orderId}`}</h1>
          <p>Historical checkout snapshot and fulfillment history</p>
        </div>
        <TableButton
          variant="secondary"
          type="button"
          disabled={busy || loading}
          onClick={() => void refresh()}
        >
          <ManagerIcon name="refresh" size={16} />
          Refresh details
        </TableButton>
      </div>
      {loadError ? (
        <TableMessage kind="error" title="Order details unavailable" message={loadError}>
          <TableButton variant="secondary" type="button" onClick={() => void refresh()}>
            Retry loading
          </TableButton>
        </TableMessage>
      ) : null}
      {loading ? (
        <TableMessage
          kind="loading"
          title="Loading order"
          message="Fetching the current saved order from FastAPI…"
        />
      ) : null}
      {actionError ? <Notice tone="danger">{actionError}</Notice> : null}
      {success ? <Notice tone="success">{success}</Notice> : null}
      {unconfirmed ? (
        <Notice tone="warning">
          Further writes are locked. Refresh the authoritative order record successfully before you
          can act again; do not assume a failed request was rolled back.
        </Notice>
      ) : null}
      {order ? (
        <>
          <section className="ss-order-summary" aria-label="Order summary">
            <div>
              <span>Order status</span>
              <StatusBadge
                label={orderStatusLabel(order.status)}
                tone={orderStatusTone(order.status)}
              />
            </div>
            <div>
              <span>Payment status</span>
              <StatusBadge
                label={paymentStatusLabel(order.payment_status)}
                tone={paymentStatusTone(order.payment_status)}
              />
            </div>
            <div>
              <span>Saved checkout total</span>
              <strong className="ss-order-grand-total">
                {order.total_amount} <small>{order.currency}</small>
              </strong>
            </div>
            <div>
              <span>Placed on</span>
              <strong className="ss-order-summary-date">{formatOrderDate(order.created_at)}</strong>
            </div>
          </section>
          <div className="ss-order-detail-grid">
            <div className="ss-order-detail-main">
              <section className="ss-order-surface" aria-labelledby="ss-order-items-title">
                <div className="ss-order-section-head">
                  <div>
                    <h2 id="ss-order-items-title">Purchased items</h2>
                    <p>Saved item names, quantities and prices at checkout</p>
                  </div>
                  <span className="ss-category-count">{order.items.length} line items</span>
                </div>
                <DataTable
                  variant="detail"
                  caption="Saved order line items"
                  rows={order.items}
                  columns={itemColumns}
                  rowKey={item => item.id}
                  emptyLabel="No saved line items were returned."
                />
                <div className="ss-order-totals" aria-label="Saved checkout totals">
                  <div>
                    <span>Merchandise subtotal</span>
                    <span>
                      {order.subtotal_amount} {order.currency}
                    </span>
                  </div>
                  <div>
                    <span>Discount</span>
                    <span>
                      {order.discount_amount} {order.currency}
                    </span>
                  </div>
                  <div>
                    <span>Delivery fee at checkout</span>
                    <span>
                      {order.delivery_fee} {order.currency}
                    </span>
                  </div>
                  <div className="ss-order-totals-final">
                    <strong>Saved order total</strong>
                    <strong>
                      {order.total_amount} {order.currency}
                    </strong>
                  </div>
                  <p>
                    Historical amounts are never recalculated from current catalog prices or
                    delivery-zone fees.
                  </p>
                </div>
              </section>
              <section className="ss-order-surface" aria-labelledby="ss-order-delivery-title">
                <div className="ss-order-section-head">
                  <div>
                    <h2 id="ss-order-delivery-title">Recipient and delivery</h2>
                    <p>Destination captured when the order was placed</p>
                  </div>
                </div>
                <div className="ss-order-address-grid">
                  <div>
                    <span>Recipient</span>
                    <strong>{order.recipient_name}</strong>
                    <p>{order.recipient_phone}</p>
                  </div>
                  <div>
                    <span>Delivery address</span>
                    <p>
                      {[
                        order.address_line1,
                        order.address_line2,
                        order.area,
                        order.city,
                        order.postal_code,
                      ]
                        .filter(Boolean)
                        .join(', ')}
                    </p>
                  </div>
                  {order.delivery_instructions ? (
                    <div>
                      <span>Delivery instructions</span>
                      <p>{order.delivery_instructions}</p>
                    </div>
                  ) : null}
                  {order.customer_note ? (
                    <div>
                      <span>Customer note</span>
                      <p>{order.customer_note}</p>
                    </div>
                  ) : null}
                </div>
                <div className="ss-order-record-meta">
                  <span>Customer record #{order.customer_id}</span>
                  <span>Checkout zone #{order.delivery_zone_id ?? '—'}</span>
                  <span>Last updated {formatOrderDate(order.updated_at)}</span>
                  {order.cancelled_at ? (
                    <span>Cancelled {formatOrderDate(order.cancelled_at)}</span>
                  ) : null}
                </div>
              </section>
            </div>
            <aside className="ss-order-detail-aside">
              <section
                className="ss-order-surface ss-order-action-card"
                aria-labelledby="ss-order-fulfillment-title"
              >
                <div className="ss-order-section-head">
                  <div>
                    <h2 id="ss-order-fulfillment-title">Fulfillment</h2>
                    <p>Only supported next actions are available</p>
                  </div>
                </div>
                <div className="ss-order-action-body">
                  <div className="ss-order-action-current">
                    <span>Current status</span>
                    <StatusBadge
                      label={orderStatusLabel(order.status)}
                      tone={orderStatusTone(order.status)}
                    />
                  </div>
                  {next && canFulfill ? (
                    <>
                      <p>
                        Next permitted step: <strong>{orderStatusLabel(next)}</strong>
                      </p>
                      <TableButton
                        variant="primary"
                        type="button"
                        onClick={() => openAction('transition')}
                        disabled={busy || loading || unconfirmed}
                      >
                        Review {orderStatusLabel(next).toLowerCase()} step{' '}
                        <ManagerIcon name="arrow" size={16} />
                      </TableButton>
                      {next === 'confirmed' ? (
                        <p className="ss-order-hint">
                          Expired stock reservations may cause the server to cancel instead of
                          confirm.
                        </p>
                      ) : null}
                      {next === 'delivered' ? (
                        <p className="ss-order-hint">
                          Delivery completion requires explicit confirmation that the COD cash was
                          physically collected.
                        </p>
                      ) : null}
                    </>
                  ) : (
                    <p className="ss-order-hint">
                      {next
                        ? 'You do not have fulfillment permission.'
                        : 'No further fulfillment transition is supported for this status.'}
                    </p>
                  )}
                  {order.status === 'pending' && canCancel ? (
                    <div className="ss-order-cancel-control">
                      <h3>Cancel pending order</h3>
                      <p>Cancellation releases inventory holds and cannot be undone.</p>
                      <TableButton
                        type="button"
                        variant="secondary"
                        onClick={() => openAction('cancel')}
                        disabled={busy || loading || unconfirmed}
                      >
                        Review cancellation
                      </TableButton>
                    </div>
                  ) : null}
                  {order.status === 'packed' || order.status === 'out_for_delivery' ? (
                    <Link className="ss-order-delivery-link" href="/manager/delivery">
                      Open delivery desk <ManagerIcon name="arrow" size={14} />
                    </Link>
                  ) : null}
                </div>
              </section>
              <section
                className="ss-order-surface ss-order-payment-card"
                aria-labelledby="ss-order-payment-title"
              >
                <div className="ss-order-section-head">
                  <div>
                    <h2 id="ss-order-payment-title">Payment record</h2>
                    <p>Read-only backend amounts</p>
                  </div>
                </div>
                <div className="ss-order-payment-body">
                  <div>
                    <span>Method</span>
                    <strong>{paymentMethodLabel(order.payment_method)}</strong>
                  </div>
                  <div>
                    <span>Payment state</span>
                    <StatusBadge
                      label={paymentStatusLabel(order.payment_status)}
                      tone={paymentStatusTone(order.payment_status)}
                    />
                  </div>
                  <div>
                    <span>Recorded amount collected</span>
                    <strong>
                      {order.paid_amount} {order.currency}
                    </strong>
                  </div>
                </div>
              </section>
              <section
                className="ss-order-surface ss-order-history"
                aria-labelledby="ss-order-history-title"
              >
                <div className="ss-order-section-head">
                  <div>
                    <h2 id="ss-order-history-title">Status history</h2>
                    <p>Recorded events from FastAPI</p>
                  </div>
                </div>
                {events.length ? (
                  <ol className="ss-order-timeline" aria-label="Order lifecycle events">
                    {events.map((event, index) => (
                      <li key={`${event.created_at}-${index}`}>
                        <span className="ss-order-timeline-dot" aria-hidden="true" />
                        <div>
                          <strong>{orderStatusLabel(event.new_status)}</strong>
                          <time dateTime={event.created_at}>
                            {formatOrderDate(event.created_at)}
                          </time>
                          {event.old_status ? (
                            <small>Previously {orderStatusLabel(event.old_status)}</small>
                          ) : null}
                          {event.note ? <p>{event.note}</p> : null}
                        </div>
                      </li>
                    ))}
                  </ol>
                ) : (
                  <p className="ss-order-history-empty">No status events were returned.</p>
                )}
              </section>
            </aside>
          </div>
        </>
      ) : null}
      {order && action ? (
        <FocusedDialog
          busy={busy}
          onClose={() => setAction(null)}
          title={
            action === 'cancel'
              ? `Cancel ${order.order_number}`
              : `Confirm ${orderStatusLabel(next!)} step`
          }
          description={
            action === 'cancel'
              ? 'Cancellation releases active inventory holds and cannot be undone.'
              : `Change ${order.order_number} from ${orderStatusLabel(order.status)} to ${next ? orderStatusLabel(next) : 'the next status'}. This is a real server-side action.`
          }
        >
          <form className="ss-order-confirm-form" onSubmit={event => void submitAction(event)}>
            {action === 'transition' ? (
              <>
                <label className="form-label" htmlFor="ss-order-status-note">
                  Status note (optional)
                </label>
                <textarea
                  className="form-control"
                  id="ss-order-status-note"
                  maxLength={500}
                  rows={3}
                  value={note}
                  onChange={event => setNote(event.target.value)}
                />
                {next === 'delivered' ? (
                  <label className="ss-order-confirm-cash">
                    <input
                      type="checkbox"
                      required
                      checked={cash}
                      onChange={event => setCash(event.target.checked)}
                    />
                    <span>
                      I confirm that COD cash was physically collected. This updates the paid amount
                      through FastAPI.
                    </span>
                  </label>
                ) : null}
              </>
            ) : (
              <>
                <label className="form-label" htmlFor="ss-order-cancel-reason">
                  Cancellation reason (required)
                </label>
                <textarea
                  className="form-control"
                  id="ss-order-cancel-reason"
                  required
                  minLength={3}
                  maxLength={500}
                  rows={3}
                  value={cancelReason}
                  onChange={event => setCancelReason(event.target.value)}
                />
              </>
            )}
            {actionError ? <Notice tone="danger">{actionError}</Notice> : null}
            <p className="ss-order-confirm-note">
              The result must be confirmed by the backend. If the response is uncertain, further
              actions will be locked until you refresh.
            </p>
            <div className="ss-dialog-actions">
              <TableButton
                type="button"
                variant="secondary"
                disabled={busy}
                onClick={() => setAction(null)}
              >
                Back
              </TableButton>
              <TableButton
                type="submit"
                variant={action === 'cancel' ? 'danger' : 'primary'}
                disabled={
                  busy || unconfirmed || (action === 'transition' && next === 'delivered' && !cash)
                }
              >
                {busy
                  ? 'Saving…'
                  : action === 'cancel'
                    ? 'Confirm cancellation'
                    : `Confirm ${next ? orderStatusLabel(next).toLowerCase() : 'transition'}`}
              </TableButton>
            </div>
          </form>
        </FocusedDialog>
      ) : null}
    </div>
  );
}
