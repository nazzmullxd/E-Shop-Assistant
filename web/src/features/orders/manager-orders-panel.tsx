'use client';
import { TableButton } from '@/components/table-button';

import Link from 'next/link';
import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { useRouter } from 'next/navigation';
import { useResource } from '@/lib/use-resource';
import { resourceScope } from '@/lib/resource-state.ts';
import { useManagerAuth } from '@/features/auth/manager-auth-provider';
import { canManage } from '@/features/workspace/workspace-access.ts';
import { ManagerIcon } from '@/features/workspace/manager-icons';
import {
  DataTable,
  TableFilterBar,
  TablePager,
  StatusBadge,
  TableMessage,
  type DataColumn,
} from '@/components/admin-table';
import { formatOrderDate, orderStatusLabel } from './orders-client.ts';
import {
  orderStatusTone,
  paymentStatusTone,
  paymentStatusLabel,
  paymentMethodLabel,
} from './payment-presentation.ts';
import {
  createManagerOrdersClient,
  ORDER_PERMISSIONS,
  ORDER_STATUSES,
  managerErrorMessage,
  type AdminPage,
  type ManagerOrderSummary,
} from './order-delivery-client.ts';

export function ManagerOrdersPanel({
  initialPage,
  initialStatus,
}: {
  initialPage: number;
  initialStatus: string;
}) {
  const router = useRouter();
  const { user, status, permissions, session } = useManagerAuth();
  const rightKey = permissions.join('|');
  const canRead = canManage(user, permissions, ORDER_PERMISSIONS.read);
  const [draftStatus, setDraftStatus] = useState(initialStatus);
  /* eslint-disable react-hooks/set-state-in-effect -- Synchronize the filter draft with server navigation. */
  useEffect(() => setDraftStatus(initialStatus), [initialStatus]);
  /* eslint-enable react-hooks/set-state-in-effect */
  const scope = resourceScope(user?.id, rightKey, initialPage, initialStatus);
  const load = useCallback(() => {
    const api = createManagerOrdersClient(session, () => session.snapshot().permissions);
    return api.list({ page: initialPage, status: initialStatus });
  }, [session, initialPage, initialStatus]);
  const {
    data: result,
    loading,
    error,
    refresh,
  } = useResource<AdminPage<ManagerOrderSummary>>({
    scope,
    enabled: status === 'authenticated' && canRead,
    load,
    describeError: managerErrorMessage,
    retain: false,
  });

  if (status !== 'authenticated' || !canRead) return null;
  const move = (page: number, filter = initialStatus) => {
    const query = new URLSearchParams();
    if (page > 1) query.set('page', String(page));
    if (filter) query.set('status', filter);
    router.push(`/manager/orders${query.size ? `?${query.toString()}` : ''}`, { scroll: false });
  };
  const apply = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    move(1, draftStatus);
  };
  const clear = () => {
    setDraftStatus('');
    move(1, '');
  };
  const columns: DataColumn<ManagerOrderSummary>[] = [
    {
      key: 'reference',
      title: 'Order',
      render: order => (
        <div className="ss-order-reference">
          <Link href={`/manager/orders/${order.id}`}>{order.order_number}</Link>
          <span>Record #{order.id}</span>
        </div>
      ),
    },
    {
      key: 'date',
      title: 'Placed',
      render: order => <span className="ss-order-subtle">{formatOrderDate(order.created_at)}</span>,
    },
    {
      key: 'customer',
      title: 'Customer',
      render: order => <span className="ss-order-customer">Customer #{order.customer_id}</span>,
    },
    {
      key: 'status',
      title: 'Order status',
      render: order => (
        <StatusBadge label={orderStatusLabel(order.status)} tone={orderStatusTone(order.status)} />
      ),
    },
    {
      key: 'payment',
      title: 'Payment',
      render: order => (
        <div className="ss-order-payment">
          <StatusBadge
            label={paymentStatusLabel(order.payment_status)}
            tone={paymentStatusTone(order.payment_status)}
          />
          <small>{paymentMethodLabel(order.payment_method)}</small>
        </div>
      ),
    },
    {
      key: 'total',
      title: 'Saved total',
      align: 'end',
      render: order => (
        <strong className="ss-order-money">
          {order.total_amount} <small>{order.currency}</small>
        </strong>
      ),
    },
    {
      key: 'actions',
      title: 'Actions',
      align: 'end',
      render: order => (
        <Link
          className="ss-table-button ss-table-button-secondary ss-order-view"
          href={`/manager/orders/${order.id}`}
          aria-label={`View order ${order.order_number}`}
        >
          View order <ManagerIcon name="arrow" size={14} />
        </Link>
      ),
    },
  ];
  const content: ReactNode = loading ? (
    <TableMessage
      kind="loading"
      title="Loading orders"
      message="Fetching the current order records from FastAPI…"
    />
  ) : error ? (
    <TableMessage kind="error" title="Orders could not be loaded" message={error}>
      <TableButton variant="secondary" type="button" onClick={() => refresh()}>
        Try again
      </TableButton>
    </TableMessage>
  ) : result?.data.length === 0 ? (
    <TableMessage
      title="No matching orders"
      message={
        initialStatus
          ? 'There are no orders in this status. Try another status or show all orders.'
          : 'There are no order records available.'
      }
    >
      {initialStatus ? (
        <TableButton variant="secondary" type="button" onClick={clear}>
          Show all orders
        </TableButton>
      ) : null}
    </TableMessage>
  ) : result ? (
    <>
      <DataTable
        caption="Manager order queue"
        variant="operational"
        rows={result.data}
        columns={columns}
        rowKey={order => order.id}
      />
      <TablePager
        label="Order"
        page={result.pagination.page}
        totalPages={result.pagination.total_pages}
        totalItems={result.pagination.total_items}
        hasPrevious={result.pagination.has_previous}
        hasNext={result.pagination.has_next}
        onPageChange={page => move(page)}
      />
    </>
  ) : null;

  return (
    <div className="ss-orders ss-orders-list">
      <div className="ss-order-page-head">
        <div>
          <span className="ss-manager-eyebrow">ORDER MANAGEMENT</span>
          <h1>Customer orders</h1>
          <p>Review saved checkout records and follow each order through fulfillment.</p>
        </div>
        <TableButton type="button" variant="secondary" disabled={loading} onClick={() => refresh()}>
          <ManagerIcon name="refresh" size={16} />
          Refresh orders
        </TableButton>
      </div>
      <section className="ss-order-surface" aria-labelledby="ss-orders-title">
        <div className="ss-order-section-head">
          <div>
            <h2 id="ss-orders-title">Order queue</h2>
            <p>Server-recorded orders · Most recently placed first</p>
          </div>
          {result ? (
            <span className="ss-category-count" aria-live="polite">
              {result.pagination.total_items.toLocaleString()}{' '}
              {initialStatus
                ? `${orderStatusLabel(initialStatus as ManagerOrderSummary['status']).toLowerCase()} `
                : ''}
              orders
            </span>
          ) : null}
        </div>
        <TableFilterBar
          onSubmit={apply}
          actions={
            <>
              <TableButton
                type="button"
                variant="ghost"
                disabled={!initialStatus && !draftStatus}
                onClick={clear}
              >
                Clear filter
              </TableButton>
              <TableButton variant="primary" type="submit" disabled={loading}>
                Apply status
              </TableButton>
            </>
          }
        >
          <div className="ss-field ss-order-status-filter">
            <label htmlFor="ss-order-filter" className="form-label">
              Fulfillment status
            </label>
            <select
              id="ss-order-filter"
              className="form-select"
              value={draftStatus}
              onChange={event => setDraftStatus(event.target.value)}
            >
              <option value="">All statuses</option>
              {ORDER_STATUSES.map(value => (
                <option key={value} value={value}>
                  {orderStatusLabel(value)}
                </option>
              ))}
            </select>
          </div>
          <div className="ss-order-filter-hint">
            Only status filtering is available in the current order API. Results are paginated
            across all matching records.
          </div>
        </TableFilterBar>
        {initialStatus ? (
          <div className="ss-category-filter-applied" role="status">
            Showing orders with status:{' '}
            <strong>{orderStatusLabel(initialStatus as ManagerOrderSummary['status'])}</strong>
          </div>
        ) : null}
        {content}
      </section>
      <p className="ss-order-footnote">
        Prices, payment states and totals are saved checkout snapshots. This screen does not alter
        historical payments or amounts.
      </p>
    </div>
  );
}
