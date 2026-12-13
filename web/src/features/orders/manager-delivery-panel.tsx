'use client';
import { TableButton } from '@/components/table-button';

import Link from 'next/link';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { useManagerAuth } from '@/features/auth/manager-auth-provider';
import { canManage } from '@/features/workspace/workspace-access.ts';
import { Notice } from '@/components/states';
import {
  DataTable,
  TablePager,
  StatusBadge,
  TableMessage,
  type DataColumn,
} from '@/components/admin-table';
import { FocusedDialog } from '@/components/focused-dialog';
import { ManagerIcon } from '@/features/workspace/manager-icons';
import { formatOrderDate, orderStatusLabel } from './orders-client.ts';
import {
  deliveryQueueSummary,
  deliveryZoneChanges,
  preparedDeliveryAction,
  createDeliveryClient,
  ORDER_PERMISSIONS,
  managerErrorMessage,
  type AdminPage,
  type DeliveryItem,
  type Zone,
} from './order-delivery-client.ts';

type ZoneEditor = { id: number; fee: string; threshold: string; minimum: string; active: boolean };
type DeliveryTab = 'queue' | 'zones';
const toEditor = (zone: Zone): ZoneEditor => ({
  id: zone.id,
  fee: zone.delivery_fee,
  threshold: zone.free_delivery_threshold ?? '',
  minimum: zone.minimum_order_amount,
  active: zone.is_active,
});
const destination = (item: DeliveryItem) =>
  [item.address_line1, item.area, item.city, item.postal_code].filter(Boolean).join(', ');

export function ManagerDeliveryPanel() {
  const { user, status, permissions, session } = useManagerAuth();
  const rights = permissions.join('|');
  const canDeliver = canManage(user, permissions, ORDER_PERMISSIONS.delivery);
  const canFulfill = canManage(user, permissions, ORDER_PERMISSIONS.fulfill);
  const [tab, setTab] = useState<DeliveryTab>('queue');
  const [queuePage, setQueuePage] = useState(1);
  const [queue, setQueue] = useState<AdminPage<DeliveryItem> | null>(null);
  const [queueError, setQueueError] = useState('');
  const [queueLoading, setQueueLoading] = useState(true);
  const [queueReload, setQueueReload] = useState(0);
  const [zones, setZones] = useState<Zone[] | null>(null);
  const [zonesError, setZonesError] = useState('');
  const [zonesLoading, setZonesLoading] = useState(true);
  const [zonesReload, setZonesReload] = useState(0);
  const [editor, setEditor] = useState<ZoneEditor | null>(null);
  const [selectedOrder, setSelectedOrder] = useState<DeliveryItem | null>(null);
  const [cashConfirmed, setCashConfirmed] = useState(false);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState('');
  const [success, setSuccess] = useState('');
  const [uncertain, setUncertain] = useState(false);
  const [rechecking, setRechecking] = useState(false);
  const writeLock = useRef(false);
  const beginWrite = () => {
    if (writeLock.current) return false;
    writeLock.current = true;
    setBusy(true);
    setActionError('');
    setSuccess('');
    return true;
  };
  const endWrite = () => {
    writeLock.current = false;
    setBusy(false);
  };
  const api = () => createDeliveryClient(session, () => session.snapshot().permissions);

  /* eslint-disable react-hooks/set-state-in-effect -- Start the permission-scoped delivery queue request. */
  useEffect(() => {
    if (status !== 'authenticated' || !canDeliver) {
      setQueue(null);
      setQueueLoading(false);
      return;
    }
    let alive = true;
    setQueue(null);
    setQueueError('');
    setQueueLoading(true);
    void api()
      .queue(queuePage)
      .then(value => {
        if (alive) setQueue(value);
      })
      .catch(e => {
        if (alive) setQueueError(managerErrorMessage(e));
      })
      .finally(() => {
        if (alive) setQueueLoading(false);
      });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status, user?.id, rights, session, canDeliver, queuePage, queueReload]);
  /* eslint-enable react-hooks/set-state-in-effect */
  /* eslint-disable react-hooks/set-state-in-effect -- Start the permission-scoped delivery-zone request. */
  useEffect(() => {
    if (status !== 'authenticated' || !canDeliver) {
      setZones(null);
      setZonesLoading(false);
      return;
    }
    let alive = true;
    setZones(null);
    setZonesError('');
    setZonesLoading(true);
    void api()
      .zones()
      .then(value => {
        if (alive) setZones(value);
      })
      .catch(e => {
        if (alive) setZonesError(managerErrorMessage(e));
      })
      .finally(() => {
        if (alive) setZonesLoading(false);
      });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status, user?.id, rights, session, canDeliver, zonesReload]);
  /* eslint-enable react-hooks/set-state-in-effect */
  // Release the uncertain-write lock only after both authoritative lists reload successfully.
  /* eslint-disable react-hooks/set-state-in-effect -- Release the uncertain-write lock only after both authoritative reads succeed. */
  useEffect(() => {
    if (rechecking && queue && !queueLoading && zones && !zonesLoading) {
      setUncertain(false);
      setRechecking(false);
    }
  }, [rechecking, queue, queueLoading, zones, zonesLoading]);
  /* eslint-enable react-hooks/set-state-in-effect */
  if (status !== 'authenticated' || !canDeliver) return null;

  const refresh = () => {
    if (busy || writeLock.current) return;
    setRechecking(uncertain);
    setQueue(null);
    setZones(null);
    setQueueError('');
    setZonesError('');
    setActionError('');
    setSuccess('');
    setSelectedOrder(null);
    setEditor(null);
    setCashConfirmed(false);
    setNote('');
    setQueueReload(value => value + 1);
    setZonesReload(value => value + 1);
  };
  const openTransition = (item: DeliveryItem) => {
    if (busy || uncertain || !canFulfill) return;
    setSelectedOrder(item);
    setEditor(null);
    setCashConfirmed(false);
    setNote('');
    setActionError('');
    setSuccess('');
  };
  async function transition(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedOrder || busy || uncertain || !canFulfill) return;
    let action: ReturnType<typeof preparedDeliveryAction>;
    try {
      action = preparedDeliveryAction(selectedOrder, { confirmedCash: cashConfirmed, note });
    } catch (e) {
      setActionError(managerErrorMessage(e));
      return;
    }
    if (!beginWrite()) return;
    try {
      await api().transition(selectedOrder.id, action.current, action.target, action.options);
      setSuccess(`${selectedOrder.order_number} updated to ${orderStatusLabel(action.target)}.`);
      setSelectedOrder(null);
      setCashConfirmed(false);
      setNote('');
      setQueue(null);
      setQueueReload(value => value + 1);
    } catch (e) {
      setUncertain(true);
      setSelectedOrder(null);
      setActionError(
        `${managerErrorMessage(e)} The transition may have committed. Inspect the order history and refresh server records before attempting another write.`
      );
    } finally {
      endWrite();
    }
  }
  async function saveZone(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editor || busy || uncertain || !zones) return;
    const original = zones.find(zone => zone.id === editor.id);
    if (!original) {
      setActionError('Refresh delivery-zone records before editing.');
      return;
    }
    let changes: ReturnType<typeof deliveryZoneChanges>;
    try {
      changes = deliveryZoneChanges(original, editor);
    } catch (e) {
      setActionError(managerErrorMessage(e));
      return;
    }
    if (!changes) {
      setEditor(null);
      setSuccess('No delivery-zone changes to save.');
      return;
    }
    if (!beginWrite()) return;
    try {
      const updated = await api().updateZone(original.id, changes);
      setZones(rows => rows?.map(zone => (zone.id === original.id ? updated : zone)) ?? null);
      setEditor(null);
      setSuccess(`Delivery zone ${original.name} updated. Existing order totals are unchanged.`);
      setZonesReload(value => value + 1);
    } catch (e) {
      setUncertain(true);
      setEditor(null);
      setActionError(
        `${managerErrorMessage(e)} The zone update may have committed. Check current zone settings and refresh before another write.`
      );
    } finally {
      endWrite();
    }
  }

  const counts = deliveryQueueSummary(queue?.data ?? []);
  const zoneRecord = editor ? zones?.find(zone => zone.id === editor.id) : null;
  const queueColumns: DataColumn<DeliveryItem>[] = [
    {
      key: 'order',
      title: 'Order',
      render: item => (
        <div className="ss-delivery-order">
          <Link href={`/manager/orders/${item.id}`}>{item.order_number}</Link>
          <small>Updated {formatOrderDate(item.updated_at)}</small>
        </div>
      ),
    },
    {
      key: 'recipient',
      title: 'Recipient',
      render: item => (
        <div className="ss-delivery-recipient">
          <strong>{item.recipient_name}</strong>
          <small>{item.recipient_phone}</small>
        </div>
      ),
    },
    {
      key: 'address',
      title: 'Delivery address',
      render: item => <span className="ss-delivery-address">{destination(item)}</span>,
    },
    {
      key: 'status',
      title: 'Dispatch state',
      render: item => (
        <StatusBadge
          label={orderStatusLabel(item.status)}
          tone={item.status === 'packed' ? 'warning' : 'info'}
        />
      ),
    },
    {
      key: 'cod',
      title: 'COD order total',
      align: 'end',
      render: item => (
        <div className="ss-delivery-money">
          <strong>
            {item.total_amount} {item.currency}
          </strong>
          <small>
            Delivery fee {item.delivery_fee} {item.currency}
          </small>
        </div>
      ),
    },
    {
      key: 'actions',
      title: 'Next step',
      align: 'end',
      render: item =>
        canFulfill ? (
          <TableButton
            type="button"
            variant="secondary"
            className="ss-delivery-row-action"
            disabled={busy || uncertain || rechecking}
            onClick={() => openTransition(item)}
          >
            {item.status === 'packed' ? 'Review dispatch' : 'Review COD collection'}{' '}
            <ManagerIcon name="arrow" size={15} />
          </TableButton>
        ) : (
          <span className="ss-delivery-readonly">View only</span>
        ),
    },
  ];
  const zoneColumns: DataColumn<Zone>[] = [
    {
      key: 'zone',
      title: 'Zone',
      render: zone => (
        <div className="ss-delivery-zone-name">
          <strong>{zone.name}</strong>
          <small>{zone.code}</small>
          {zone.description ? <small>{zone.description}</small> : null}
        </div>
      ),
    },
    {
      key: 'status',
      title: 'Availability',
      render: zone => (
        <StatusBadge
          label={zone.is_active ? 'Active' : 'Inactive'}
          tone={zone.is_active ? 'success' : 'neutral'}
        />
      ),
    },
    {
      key: 'fee',
      title: 'Delivery fee',
      align: 'end',
      render: zone => <strong className="ss-delivery-amount">{zone.delivery_fee} BDT</strong>,
    },
    {
      key: 'threshold',
      title: 'Free delivery above',
      align: 'end',
      render: zone => (
        <span className="ss-delivery-amount">
          {zone.free_delivery_threshold === null
            ? 'Disabled'
            : `${zone.free_delivery_threshold} BDT`}
        </span>
      ),
    },
    {
      key: 'minimum',
      title: 'Minimum order',
      align: 'end',
      render: zone => <span className="ss-delivery-amount">{zone.minimum_order_amount} BDT</span>,
    },
    {
      key: 'coverage',
      title: 'Active coverage',
      align: 'end',
      render: zone => (
        <span className="ss-delivery-amount">{zone.active_coverage_count} areas</span>
      ),
    },
    {
      key: 'actions',
      title: 'Manage',
      align: 'end',
      render: zone => (
        <TableButton
          type="button"
          variant="secondary"
          disabled={busy || uncertain || rechecking}
          onClick={() => {
            setEditor(toEditor(zone));
            setSelectedOrder(null);
            setActionError('');
            setSuccess('');
          }}
        >
          Edit zone
        </TableButton>
      ),
    },
  ];
  return (
    <div className="ss-delivery-workspace">
      <div className="ss-delivery-heading">
        <div>
          <span className="ss-manager-eyebrow">DELIVERY OPERATIONS</span>
          <h1>Delivery desk</h1>
          <p>
            Dispatch ready orders, confirm physical COD collection, and maintain delivery pricing.
          </p>
        </div>
        <TableButton
          type="button"
          variant="secondary"
          disabled={busy || queueLoading || zonesLoading}
          onClick={refresh}
        >
          <ManagerIcon name="refresh" size={16} />
          Refresh records
        </TableButton>
      </div>
      <div className="ss-delivery-tabs" role="group" aria-label="Delivery workspace views">
        <button
          type="button"
          aria-pressed={tab === 'queue'}
          aria-controls="ss-delivery-queue-view"
          onClick={() => setTab('queue')}
        >
          <ManagerIcon name="truck" size={17} />
          Delivery queue
        </button>
        <button
          type="button"
          aria-pressed={tab === 'zones'}
          aria-controls="ss-delivery-zones-view"
          onClick={() => setTab('zones')}
        >
          <ManagerIcon name="layers" size={17} />
          Delivery zones
        </button>
      </div>
      <div aria-live="polite" className="ss-delivery-notices">
        {actionError ? <Notice tone="danger">{actionError}</Notice> : null}
        {success ? <Notice tone="success">{success}</Notice> : null}
        {uncertain ? (
          <Notice tone="warning">
            The last write was not confirmed. Review the affected order or zone, then select Refresh
            records. All delivery and zone changes remain locked until both server lists reload
            successfully.
          </Notice>
        ) : null}
        {rechecking ? (
          <p role="status" className="ss-delivery-rechecking">
            Rechecking current server records before enabling further changes…
          </p>
        ) : null}
      </div>
      <section
        id="ss-delivery-queue-view"
        className="ss-delivery-surface"
        hidden={tab !== 'queue'}
        aria-labelledby="ss-delivery-queue-title"
      >
        <div className="ss-delivery-section-head">
          <div>
            <h2 id="ss-delivery-queue-title">Ready for delivery</h2>
            <p>
              Only packed and out-for-delivery orders appear here. The figures below describe this
              page, not the entire queue.
            </p>
          </div>
          {queue ? (
            <span className="ss-delivery-page-count">
              {queue.pagination.total_items} in total queue
            </span>
          ) : null}
        </div>
        {queue && !queueError ? (
          <div className="ss-delivery-snapshot" aria-label="Current queue page status summary">
            <div>
              <span className="ss-delivery-snapshot-mark ss-delivery-snapshot-packed">
                <ManagerIcon name="box" size={18} />
              </span>
              <div>
                <strong>{counts.packed}</strong>
                <small>Packed · on this page</small>
              </div>
            </div>
            <div>
              <span className="ss-delivery-snapshot-mark ss-delivery-snapshot-moving">
                <ManagerIcon name="truck" size={18} />
              </span>
              <div>
                <strong>{counts.inTransit}</strong>
                <small>Out for delivery · on this page</small>
              </div>
            </div>
          </div>
        ) : null}
        {queueLoading ? (
          <TableMessage
            kind="loading"
            title="Loading delivery queue"
            message="Retrieving the latest server-owned dispatch records…"
          />
        ) : queueError ? (
          <TableMessage kind="error" title="Delivery queue unavailable" message={queueError}>
            <TableButton
              type="button"
              variant="secondary"
              onClick={() => setQueueReload(value => value + 1)}
            >
              Try again
            </TableButton>
          </TableMessage>
        ) : queue?.data.length === 0 ? (
          <TableMessage
            title="No active deliveries"
            message="No packed or in-transit orders on this page. Check the order workspace for other statuses."
          />
        ) : queue ? (
          <>
            <DataTable
              caption="Delivery desk queue"
              rows={queue.data}
              columns={queueColumns}
              rowKey={item => item.id}
              variant="operational"
            />
            <TablePager
              label="Delivery queue"
              page={queue.pagination.page}
              totalPages={queue.pagination.total_pages}
              totalItems={queue.pagination.total_items}
              hasPrevious={queue.pagination.has_previous}
              hasNext={queue.pagination.has_next}
              disabled={busy || rechecking || uncertain}
              onPageChange={page => setQueuePage(page)}
            />
          </>
        ) : null}
        <div className="ss-delivery-footnote">
          <ManagerIcon name="lock" size={15} />
          <p>
            Delivery transitions are sequential: packed → out for delivery → delivered. COD
            collection is confirmed only when completing delivery; payment data is recorded by the
            server.
          </p>
        </div>
      </section>
      <section
        id="ss-delivery-zones-view"
        className="ss-delivery-surface"
        hidden={tab !== 'zones'}
        aria-labelledby="ss-delivery-zones-title"
      >
        <div className="ss-delivery-section-head">
          <div>
            <h2 id="ss-delivery-zones-title">Delivery zones & pricing</h2>
            <p>
              Configure future checkout quotes. Saved order fees and totals are never recalculated
              by this screen.
            </p>
          </div>
          {zones ? (
            <span className="ss-delivery-page-count">{zones.length} configured zones</span>
          ) : null}
        </div>
        <div className="ss-delivery-pricing-hint">
          <ManagerIcon name="alert" size={16} />
          <p>
            Zone activation does not create geographic coverage. Coverage counts are read-only; only
            existing zone fees, thresholds, minimums and active state can be changed.
          </p>
        </div>
        {zonesLoading ? (
          <TableMessage
            kind="loading"
            title="Loading delivery zones"
            message="Reading current zone configuration…"
          />
        ) : zonesError ? (
          <TableMessage kind="error" title="Zone settings unavailable" message={zonesError}>
            <TableButton
              variant="secondary"
              type="button"
              onClick={() => setZonesReload(value => value + 1)}
            >
              Try again
            </TableButton>
          </TableMessage>
        ) : zones?.length === 0 ? (
          <TableMessage
            title="No delivery zones configured"
            message="No configured delivery zones were found."
          />
        ) : zones ? (
          <DataTable
            caption="Configured delivery zones"
            rows={zones}
            columns={zoneColumns}
            rowKey={zone => zone.id}
            variant="operational"
          />
        ) : null}
      </section>
      {selectedOrder ? (
        <FocusedDialog
          title={
            selectedOrder.status === 'packed'
              ? `Dispatch ${selectedOrder.order_number}`
              : `Complete COD delivery · ${selectedOrder.order_number}`
          }
          description={
            selectedOrder.status === 'packed'
              ? 'Review the recipient and destination before dispatching. This creates a real order-status event.'
              : 'Confirm physical cash collection before recording delivery and payment.'
          }
          busy={busy}
          onClose={() => {
            setSelectedOrder(null);
            setNote('');
            setCashConfirmed(false);
            setActionError('');
          }}
        >
          <form className="ss-delivery-action-form" onSubmit={event => void transition(event)}>
            <div className="ss-delivery-action-review">
              <div>
                <span>Recipient</span>
                <strong>{selectedOrder.recipient_name}</strong>
                <small>{selectedOrder.recipient_phone}</small>
              </div>
              <div>
                <span>Destination</span>
                <strong>{destination(selectedOrder)}</strong>
              </div>
              <div>
                <span>Current status</span>
                <StatusBadge
                  label={orderStatusLabel(selectedOrder.status)}
                  tone={selectedOrder.status === 'packed' ? 'warning' : 'info'}
                />
              </div>
              <div>
                <span>Next step</span>
                <strong>
                  {selectedOrder.status === 'packed' ? 'Out for delivery' : 'Delivered'}
                </strong>
              </div>
            </div>
            {selectedOrder.status === 'out_for_delivery' ? (
              <div className="ss-delivery-cash-review">
                <span>COD amount to collect</span>
                <strong>
                  {selectedOrder.total_amount} {selectedOrder.currency}
                </strong>
                <small>
                  The checkout total is a saved backend amount, including the{' '}
                  {selectedOrder.delivery_fee} {selectedOrder.currency} delivery fee. Verify the
                  physical cash collected before confirming.
                </small>
                <label>
                  <input
                    type="checkbox"
                    required
                    checked={cashConfirmed}
                    onChange={event => setCashConfirmed(event.target.checked)}
                  />
                  <span>I physically collected the full COD amount shown above.</span>
                </label>
              </div>
            ) : null}
            <div className="ss-delivery-field">
              <label className="form-label" htmlFor="ss-delivery-note">
                Status note (optional)
              </label>
              <textarea
                id="ss-delivery-note"
                className="form-control"
                rows={3}
                maxLength={500}
                value={note}
                onChange={event => setNote(event.target.value)}
                placeholder="Add a factual handoff or delivery note"
              />
              <small>Up to 500 characters. Saved in backend order status history.</small>
            </div>
            {actionError ? <Notice tone="danger">{actionError}</Notice> : null}
            <div className="ss-dialog-actions">
              <TableButton
                type="button"
                variant="secondary"
                disabled={busy}
                onClick={() => {
                  setSelectedOrder(null);
                  setActionError('');
                }}
              >
                Cancel
              </TableButton>
              <TableButton
                type="submit"
                variant="primary"
                disabled={
                  busy ||
                  uncertain ||
                  (selectedOrder.status === 'out_for_delivery' && !cashConfirmed)
                }
              >
                {busy
                  ? 'Confirming…'
                  : selectedOrder.status === 'packed'
                    ? 'Confirm dispatch'
                    : 'Confirm cash and delivery'}
              </TableButton>
            </div>
          </form>
        </FocusedDialog>
      ) : null}
      {editor && zoneRecord ? (
        <FocusedDialog
          title={`Edit ${zoneRecord.name}`}
          description="Update future delivery quotes. Existing placed orders retain their historical checkout totals."
          busy={busy}
          onClose={() => {
            setEditor(null);
            setActionError('');
          }}
        >
          <form className="ss-delivery-zone-form" onSubmit={event => void saveZone(event)}>
            <div className="ss-delivery-zone-summary">
              <div>
                <span>Zone code</span>
                <strong>{zoneRecord.code}</strong>
              </div>
              <div>
                <span>Active coverage</span>
                <strong>{zoneRecord.active_coverage_count} areas</strong>
              </div>
            </div>
            <div className="ss-delivery-zone-fields">
              <div>
                <label className="form-label" htmlFor="ss-zone-fee">
                  Delivery fee (BDT)
                </label>
                <input
                  id="ss-zone-fee"
                  className="form-control"
                  type="text"
                  inputMode="decimal"
                  required
                  value={editor.fee}
                  onChange={event =>
                    setEditor(value => (value ? { ...value, fee: event.target.value } : null))
                  }
                />
              </div>
              <div>
                <label className="form-label" htmlFor="ss-zone-threshold">
                  Free delivery above (BDT)
                </label>
                <input
                  id="ss-zone-threshold"
                  className="form-control"
                  type="text"
                  inputMode="decimal"
                  value={editor.threshold}
                  placeholder="Disabled when empty"
                  onChange={event =>
                    setEditor(value => (value ? { ...value, threshold: event.target.value } : null))
                  }
                />
              </div>
              <div>
                <label className="form-label" htmlFor="ss-zone-minimum">
                  Minimum order (BDT)
                </label>
                <input
                  id="ss-zone-minimum"
                  className="form-control"
                  type="text"
                  inputMode="decimal"
                  required
                  value={editor.minimum}
                  onChange={event =>
                    setEditor(value => (value ? { ...value, minimum: event.target.value } : null))
                  }
                />
              </div>
            </div>
            <label className="ss-delivery-zone-active">
              <input
                type="checkbox"
                checked={editor.active}
                onChange={event =>
                  setEditor(value => (value ? { ...value, active: event.target.checked } : null))
                }
              />
              <span>
                <strong>Zone active</strong>
                <small>
                  Only controls whether the configured zone can be used for eligible future orders.
                  It does not add coverage.
                </small>
              </span>
            </label>
            <div className="ss-delivery-pricing-hint">
              <ManagerIcon name="alert" size={16} />
              <p>
                Changes affect future delivery quotes, not existing orders. Saving may change
                checkout eligibility.
              </p>
            </div>
            {actionError ? <Notice tone="danger">{actionError}</Notice> : null}
            <div className="ss-dialog-actions">
              <TableButton
                type="button"
                variant="secondary"
                disabled={busy}
                onClick={() => {
                  setEditor(null);
                  setActionError('');
                }}
              >
                Cancel
              </TableButton>
              <TableButton type="submit" variant="primary" disabled={busy || uncertain}>
                {busy ? 'Saving…' : 'Confirm zone changes'}
              </TableButton>
            </div>
          </form>
        </FocusedDialog>
      ) : null}
    </div>
  );
}
