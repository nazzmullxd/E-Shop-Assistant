'use client';
import { TableButton } from '@/components/table-button';

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
  type KeyboardEvent,
} from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useManagerAuth } from '@/features/auth/manager-auth-provider';
import { canManage } from '@/features/workspace/workspace-access.ts';
import {
  createInventoryClient,
  INVENTORY_PERMISSIONS,
  ALERT_TYPES,
  BATCH_STATUSES,
  ADJUSTMENT_TYPES,
  MOVEMENT_TYPES,
  inventoryId,
  inventoryErrorMessage,
  newStockAttempt,
  readPendingStock,
  writePendingStock,
  clearPendingStock,
  type InventoryPage,
  type InventoryAvailability,
  type InventoryBatch,
  type InventoryAlert,
  type InventoryMovement,
  type InventoryReconciliation,
  type StockReceiptForm,
  type StockAdjustmentForm,
  type BatchStatusForm,
  type PendingStock,
  type StockAttempt,
} from './inventory-client.ts';
import { Notice } from '@/components/states';
import {
  DataTable,
  TablePager,
  TableMessage,
  StatusBadge,
  type DataColumn,
} from '@/components/admin-table';
import { FocusedDialog } from '@/components/focused-dialog';
import { FormField, SelectField, TextareaField } from '@/components/forms';
import { InventoryVariantPicker } from './inventory-variant-picker';
import { ManagerIcon } from '@/features/workspace/manager-icons';
import { useResource } from '@/lib/use-resource';
import { resourceScope, type ResourceView } from '@/lib/resource-state.ts';

type View = 'overview' | 'batches' | 'alerts' | 'movements' | 'reconciliation';
type Action = 'receive' | 'adjustment' | 'status' | null;
const views: readonly { key: View; name: string; description: string }[] = [
  { key: 'overview', name: 'Overview', description: 'Availability for the selected variant' },
  { key: 'batches', name: 'Batches', description: 'Received lots and current batch states' },
  { key: 'alerts', name: 'Alerts', description: 'Backend stock warning records' },
  { key: 'movements', name: 'Movements', description: 'Read-only stock ledger' },
  {
    key: 'reconciliation',
    name: 'Reconciliation',
    description: 'Reservation and balance diagnostics',
  },
];
const blankReceipt = (): StockReceiptForm => ({
  quantity: '',
  batch_code: '',
  expiry_date: '',
  supplier_reference: '',
  status: 'available',
});
const blankAdjustment = (): StockAdjustmentForm => ({
  movement_type: 'adjustment_out',
  quantity: '',
  reason: '',
});
const blankStatus = (): BatchStatusForm => ({ status: 'quarantined', reason: '' });
const readable = (value: unknown) =>
  value === null || value === undefined || value === '' ? '—' : String(value);
const nice = (value: string) =>
  value.replaceAll('_', ' ').replace(/\b\w/g, letter => letter.toUpperCase());
const badgeTone = (value: string): 'neutral' | 'success' | 'warning' | 'danger' | 'info' => {
  if (['expired', 'low_stock', 'expiry_writeoff', 'damage'].includes(value)) return 'danger';
  if (['expiring', 'quarantined', 'adjustment_out'].includes(value)) return 'warning';
  if (['available', 'receipt', 'adjustment_in'].includes(value)) return 'success';
  return 'neutral';
};
function stockStore() {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}
function Panel({
  title,
  description,
  extra,
  children,
}: {
  title: string;
  description?: string;
  extra?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="ss-inv-panel">
      <header className="ss-inv-panel-head">
        <div>
          <h2>{title}</h2>
          {description ? <p>{description}</p> : null}
        </div>
        {extra}
      </header>
      <div className="ss-inv-panel-body">{children}</div>
    </section>
  );
}
function ReportState({
  loading,
  error,
  title,
  onRetry,
}: {
  loading: boolean;
  error?: string;
  title: string;
  onRetry: () => void;
}) {
  if (loading) {
    return (
      <TableMessage
        title={`Loading ${title.toLowerCase()}`}
        message="Checking current records with FastAPI…"
        kind="loading"
      />
    );
  }
  if (error) {
    return (
      <TableMessage title={`${title} unavailable`} message={error} kind="error">
        <TableButton type="button" variant="secondary" onClick={onRetry}>
          Try again
        </TableButton>
      </TableMessage>
    );
  }
  return null;
}

function InventoryReport<T>({
  resource: { loading, error, data: report, refresh },
  title,
  columns,
  rowKey,
  caption,
  emptyLabel,
  onPageChange,
  variant = 'operational',
}: {
  resource: ResourceView<InventoryPage<T>> & { refresh: () => Promise<boolean> };
  title: string;
  columns: DataColumn<T>[];
  rowKey: (row: T) => string | number;
  caption: string;
  emptyLabel: string;
  onPageChange: (page: number) => void;
  variant?: 'operational' | 'detail';
}) {
  if (loading || error) {
    return <ReportState loading={loading} error={error} title={title} onRetry={refresh} />;
  }
  if (!report) return null;
  const page = report.pagination;
  return (
    <>
      <DataTable
        rows={report.data}
        rowKey={rowKey}
        columns={columns}
        caption={caption}
        variant={variant}
        emptyLabel={emptyLabel}
      />
      <TablePager
        page={page.page}
        totalPages={page.total_pages}
        totalItems={page.total_items}
        hasPrevious={page.has_previous}
        hasNext={page.has_next}
        onPageChange={onPageChange}
        label={title}
      />
    </>
  );
}
function StockDialogActions({
  busy,
  blocked,
  error,
  label,
  pendingLabel,
  onClose,
  children,
}: {
  busy: boolean;
  blocked: boolean;
  error: string;
  label: string;
  pendingLabel: string;
  onClose: () => void;
  children?: ReactNode;
}) {
  return (
    <>
      {error ? (
        <p role="alert" className="ss-inv-selector-error">
          {error}
        </p>
      ) : null}
      <div className="ss-dialog-actions">
        <TableButton variant="secondary" disabled={busy} type="button" onClick={onClose}>
          Cancel
        </TableButton>
        {children}
        <TableButton variant="primary" type="submit" disabled={blocked}>
          {busy ? pendingLabel : label}
        </TableButton>
      </div>
    </>
  );
}

const movementColumns: DataColumn<InventoryMovement>[] = [
  { key: 'id', title: 'Movement', render: row => <strong>#{row.id}</strong> },
  {
    key: 'type',
    title: 'Type',
    render: row => (
      <StatusBadge label={nice(row.movement_type)} tone={badgeTone(row.movement_type)} />
    ),
  },
  { key: 'batch', title: 'Batch', render: row => `#${row.batch_id}` },
  {
    key: 'delta',
    title: 'Quantity change',
    align: 'end',
    render: row => <strong className="ss-inv-amount">{readable(row.quantity_delta)}</strong>,
  },
  {
    key: 'after',
    title: 'Ledger after',
    align: 'end',
    render: row => readable(row.quantity_after),
  },
  {
    key: 'recorded',
    title: 'Recorded',
    render: row => <time dateTime={row.created_at}>{readable(row.created_at)}</time>,
  },
];
const reconColumns: DataColumn<InventoryReconciliation>[] = [
  { key: 'batch', title: 'Batch', render: row => <strong>#{row.batch_id}</strong> },
  {
    key: 'status',
    title: 'Status',
    render: row => <StatusBadge label={nice(row.status)} tone={badgeTone(row.status)} />,
  },
  {
    key: 'remaining',
    title: 'Remaining',
    align: 'end',
    render: row => readable(row.remaining_quantity),
  },
  {
    key: 'reserved',
    title: 'Reserved',
    align: 'end',
    render: row => readable(row.reserved_quantity),
  },
  {
    key: 'stale',
    title: 'Stale reserved',
    align: 'end',
    render: row => readable(row.stale_reserved_quantity),
  },
  {
    key: 'issues',
    title: 'Diagnostics',
    render: row =>
      row.issues.length ? (
        <span className="ss-inv-issue">{row.issues.join(', ')}</span>
      ) : (
        <StatusBadge label="No reported issues" tone="success" />
      ),
  },
];

export function InventoryPanel({ initialVariantId }: { initialVariantId: string }) {
  const router = useRouter();
  const { user, permissions, status, session } = useManagerAuth();
  const rights = permissions.join('|');
  const canRead = canManage(user, permissions, INVENTORY_PERMISSIONS.read);
  const canReceive = canManage(user, permissions, INVENTORY_PERMISSIONS.receive);
  const canAdjust = canManage(user, permissions, INVENTORY_PERMISSIONS.adjust);
  const canLedger = canManage(user, permissions, INVENTORY_PERMISSIONS.ledger);
  const api = useCallback(
    () => createInventoryClient(session, () => session.snapshot().permissions),
    [session]
  );
  const [view, setView] = useState<View>('overview');
  const [dialog, setDialog] = useState<Action>(null);
  const [lookup, setLookup] = useState(initialVariantId);
  const [variant, setVariant] = useState(initialVariantId ? Number(initialVariantId) : 0);
  const [batchFilter, setBatchFilter] = useState('');
  const [expiringBefore, setExpiringBefore] = useState('');
  const [batchPage, setBatchPage] = useState(1);
  const [alertsKind, setAlertsKind] = useState('');
  const [daysAhead, setDaysAhead] = useState('30');
  const [alertPage, setAlertPage] = useState(1);
  const [movementKind, setMovementKind] = useState('');
  const [movementPage, setMovementPage] = useState(1);
  const [reconPage, setReconPage] = useState(1);
  const scope = resourceScope(user?.id, rights);
  const enabled = status === 'authenticated' && canRead;
  const options = { describeError: inventoryErrorMessage, retain: false };
  const availability = useResource<InventoryAvailability>({
    ...options,
    scope: resourceScope(scope, variant),
    enabled: enabled && Boolean(variant),
    load: useCallback(() => api().availability(variant), [api, variant]),
  });
  const batches = useResource<InventoryPage<InventoryBatch>>({
    ...options,
    scope: resourceScope(scope, variant, batchPage, batchFilter, expiringBefore),
    enabled: enabled && Boolean(variant),
    load: useCallback(
      () =>
        api().batches(variant, {
          page: batchPage,
          status: batchFilter,
          expiring_before: expiringBefore,
        }),
      [api, variant, batchPage, batchFilter, expiringBefore]
    ),
  });
  const alerts = useResource<InventoryPage<InventoryAlert>>({
    ...options,
    scope: resourceScope(scope, variant, alertPage, alertsKind, daysAhead),
    enabled,
    load: useCallback(
      () =>
        api().alerts({
          page: alertPage,
          kind: alertsKind,
          days_ahead: daysAhead,
          variant_id: variant || null,
        }),
      [api, variant, alertPage, alertsKind, daysAhead]
    ),
  });
  const movements = useResource<InventoryPage<InventoryMovement>>({
    ...options,
    scope: resourceScope(scope, variant, movementPage, movementKind),
    enabled: enabled && canLedger,
    load: useCallback(
      () =>
        api().movements({
          page: movementPage,
          variant_id: variant || null,
          movement_type: movementKind,
        }),
      [api, variant, movementPage, movementKind]
    ),
  });
  const reconciliation = useResource<InventoryPage<InventoryReconciliation>>({
    ...options,
    scope: resourceScope(scope, variant, reconPage),
    enabled: enabled && canLedger,
    load: useCallback(
      () => api().reconciliation({ page: reconPage, variant_id: variant || null }),
      [api, variant, reconPage]
    ),
  });
  const reports = [availability, batches, alerts, movements, reconciliation];
  const loading = reports.some(report => report.loading);
  const refresh = () => reports.forEach(report => report.refresh());
  const reportStatus = loading
    ? 'Refreshing from server…'
    : reports.some(report => report.error)
      ? 'Some reports unavailable'
      : 'Reports checked';
  const [receiptVariant, setReceiptVariant] = useState(initialVariantId);
  const [receipt, setReceipt] = useState<StockReceiptForm>(blankReceipt);
  const [adjustBatch, setAdjustBatch] = useState('');
  const [adjustment, setAdjustment] = useState<StockAdjustmentForm>(blankAdjustment);
  const [statusBatch, setStatusBatch] = useState('');
  const [batchStatus, setBatchStatus] = useState<BatchStatusForm>(blankStatus);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState('');
  const [feedback, setFeedback] = useState('');
  const writeLock = useRef(false);
  async function runAction(
    work: () => Promise<void>,
    onError: (error: unknown) => void,
    clearFeedback = true
  ) {
    if (writeLock.current) return;
    writeLock.current = true;
    setBusy(true);
    setActionError('');
    if (clearFeedback) setFeedback('');
    try {
      await work();
    } catch (error) {
      onError(error);
    } finally {
      writeLock.current = false;
      setBusy(false);
    }
  }
  const [pending, setPending] = useState<PendingStock>({ corrupt: true });
  const [pendingReady, setPendingReady] = useState(false);
  const [statusUncertain, setStatusUncertain] = useState(false);
  /* eslint-disable react-hooks/set-state-in-effect -- Restore the actor-scoped pending operation from browser storage after hydration. */
  useEffect(() => {
    setPendingReady(false);
    setPending(user?.id ? readPendingStock(stockStore(), user.id) : null);
    setPendingReady(true);
  }, [user?.id]);
  /* eslint-enable react-hooks/set-state-in-effect */
  /* eslint-disable react-hooks/set-state-in-effect -- Remove ledger-only views when server permissions change. */
  useEffect(() => {
    if (!canLedger && ['movements', 'reconciliation'].includes(view)) setView('overview');
  }, [canLedger, view]);
  /* eslint-enable react-hooks/set-state-in-effect */
  if (status !== 'authenticated') return null;
  if (!canRead) {
    return (
      <TableMessage
        title="Inventory unavailable"
        message="Your staff permissions do not allow inventory viewing."
        kind="restricted"
      />
    );
  }
  const stockPending = Boolean(pending) || !pendingReady;
  const selectVariant = (id: number) => {
    setLookup(String(id));
    setVariant(id);
    setReceiptVariant(String(id));
    setBatchPage(1);
    setAlertPage(1);
    setMovementPage(1);
    setReconPage(1);
    setActionError('');
    router.replace(`/manager/inventory?variant_id=${id}`, { scroll: false });
  };
  const findVariant = (event: FormEvent) => {
    event.preventDefault();
    if (writeLock.current) return;
    setActionError('');
    try {
      selectVariant(inventoryId(lookup));
    } catch (error) {
      setActionError(inventoryErrorMessage(error));
    }
  };
  const openAction = (action: Exclude<Action, null>, id?: number) => {
    if (action === 'status' && statusUncertain) return;
    setActionError('');
    setFeedback('');
    if (action === 'receive' && id) setReceiptVariant(String(id));
    if (action === 'adjustment' && id) setAdjustBatch(String(id));
    if (action === 'status' && id) setStatusBatch(String(id));
    setDialog(action);
  };
  async function submitStock(kind: 'receipt' | 'adjustment', event: FormEvent) {
    event.preventDefault();
    if (busy || writeLock.current || !user || !pendingReady || pending) return;
    setActionError('');
    setFeedback('');
    let attempt: StockAttempt;
    try {
      attempt = newStockAttempt(
        kind,
        user.id,
        inventoryId(kind === 'receipt' ? receiptVariant : adjustBatch),
        kind === 'receipt' ? receipt : adjustment
      );
    } catch (error) {
      setActionError(inventoryErrorMessage(error));
      return;
    }
    const target = kind === 'receipt' ? 'variant' : 'batch';
    if (
      !window.confirm(
        `Confirm ${kind === 'receipt' ? 'receiving' : 'adjusting'} ${String(attempt.payload.quantity)} units for ${target} #${attempt.entityId}? The backend will record a stock ledger movement.`
      )
    ) {
      return;
    }
    try {
      // Persist before transmitting. A storage failure must block the POST.
      writePendingStock(stockStore(), attempt);
      setPending(attempt);
    } catch (error) {
      setActionError(inventoryErrorMessage(error));
      return;
    }
    await sendAttempt(attempt);
  }
  async function sendAttempt(attempt: StockAttempt) {
    if (busy || !user || attempt.userId !== user.id) return;
    await runAction(
      async () => {
        const result =
          attempt.kind === 'receipt'
            ? await api().receive(
                attempt.entityId,
                attempt.payload as unknown as StockReceiptForm,
                attempt.key
              )
            : await api().adjust(
                attempt.entityId,
                attempt.payload as unknown as StockAdjustmentForm,
                attempt.key
              );
        clearPendingStock(stockStore(), user.id);
        setPending(null);
        setFeedback(
          `${attempt.kind === 'receipt' ? 'Stock receipt' : 'Stock adjustment'} confirmed by FastAPI${result.replayed ? ' (existing operation replayed)' : ''}. Batch #${result.batch.id}; ledger movement #${result.movement.id}.`
        );
        if (attempt.kind === 'receipt') {
          setReceipt(blankReceipt());
          selectVariant(attempt.entityId);
        } else {
          setAdjustment(blankAdjustment());
        }
        setDialog(null);
        refresh();
      },
      error =>
        setActionError(
          `${inventoryErrorMessage(error)} The request may have committed. Verify the batch/ledger before discarding this attempt; retry uses the same key and payload.`
        )
    );
  }
  function discardAttempt() {
    if (!user || busy || writeLock.current || !pending) return;
    if (
      !window.confirm(
        'Have you checked the stock batch and ledger on the server? Discarding this attempt permits a NEW stock operation and can duplicate an uncertain earlier operation.'
      )
    ) {
      return;
    }
    try {
      clearPendingStock(stockStore(), user.id);
      setPending(null);
      setActionError('');
      setFeedback(
        'Pending attempt discarded at your instruction. Refresh server stock records before another change.'
      );
      refresh();
    } catch (error) {
      setActionError(inventoryErrorMessage(error));
    }
  }
  async function submitStatus(event: FormEvent) {
    event.preventDefault();
    if (!canReceive || busy || writeLock.current || statusUncertain || stockPending) return;
    let id: number;
    try {
      id = inventoryId(statusBatch);
      if (
        !window.confirm(
          `Confirm changing batch #${id} to ${batchStatus.status}? FastAPI checks reservations and allowed transitions.`
        )
      ) {
        return;
      }
    } catch (error) {
      setActionError(inventoryErrorMessage(error));
      return;
    }
    await runAction(
      async () => {
        const result = await api().setStatus(id, batchStatus);
        setFeedback(
          result.changed
            ? `Batch #${id} status updated by FastAPI to ${result.batch.status}.`
            : `Batch #${id} already had this status; no change made.`
        );
        setBatchStatus(blankStatus());
        setDialog(null);
        refresh();
      },
      error => {
        setStatusUncertain(true);
        setActionError(
          `${inventoryErrorMessage(error)} Check the batch's current status before attempting another change; no automatic retry will occur.`
        );
      }
    );
  }
  async function verifyStatus() {
    let id: number;
    try {
      id = inventoryId(statusBatch);
    } catch (error) {
      setActionError(inventoryErrorMessage(error));
      return;
    }
    await runAction(
      async () => {
        const result = await api().batch(id);
        setFeedback(
          `Current backend status for batch #${id}: ${result.status}, remaining ${result.remaining_quantity}.`
        );
        setStatusUncertain(false);
        refresh();
      },
      error => setActionError(inventoryErrorMessage(error)),
      false
    );
  }
  const batchColumns: DataColumn<InventoryBatch>[] = [
    {
      key: 'batch',
      title: 'Batch',
      render: row => (
        <div className="ss-inv-row-primary">
          <strong>#{row.id}</strong>
          <small>{row.batch_code ?? 'No batch code'}</small>
        </div>
      ),
    },
    {
      key: 'status',
      title: 'Status',
      render: row => <StatusBadge label={nice(row.status)} tone={badgeTone(row.status)} />,
    },
    {
      key: 'remaining',
      title: 'Remaining quantity',
      align: 'end',
      render: row => <strong className="ss-inv-amount">{readable(row.remaining_quantity)}</strong>,
    },
    {
      key: 'received',
      title: 'Received',
      align: 'end',
      mobileHidden: true,
      render: row => readable(row.received_quantity),
    },
    { key: 'expiry', title: 'Expiry', render: row => readable(row.expiry_date) },
    {
      key: 'actions',
      title: 'Actions',
      align: 'end',
      render: row => (
        <div className="ss-inv-row-actions">
          {canAdjust ? (
            <TableButton
              type="button"
              variant="secondary"
              disabled={stockPending || busy}
              onClick={() => openAction('adjustment', row.id)}
            >
              Adjust
            </TableButton>
          ) : null}
          {canReceive ? (
            <TableButton
              type="button"
              variant="ghost"
              disabled={stockPending || busy || statusUncertain}
              onClick={() => openAction('status', row.id)}
            >
              Change status
            </TableButton>
          ) : null}
        </div>
      ),
    },
  ];
  const alertColumns: DataColumn<InventoryAlert>[] = [
    {
      key: 'type',
      title: 'Alert',
      render: row => <StatusBadge label={nice(row.kind)} tone={badgeTone(row.kind)} />,
    },
    {
      key: 'variant',
      title: 'Variant',
      render: row => (
        <button
          type="button"
          className="ss-inv-link"
          onClick={() => {
            selectVariant(row.variant_id);
            setView('overview');
          }}
        >
          Variant #{row.variant_id}
        </button>
      ),
    },
    { key: 'batch', title: 'Batch', render: row => readable(row.batch_id) },
    {
      key: 'quantity',
      title: 'Quantity',
      align: 'end',
      render: row => <span className="ss-inv-amount">{readable(row.quantity)}</span>,
    },
    { key: 'expiry', title: 'Expiry date', render: row => readable(row.expiry_date) },
  ];
  const allowedViews = views.filter(
    item => canLedger || !['movements', 'reconciliation'].includes(item.key)
  );
  const chooseByKey = (event: KeyboardEvent<HTMLButtonElement>, key: View) => {
    const position = allowedViews.findIndex(item => item.key === key);
    const destination =
      event.key === 'ArrowRight'
        ? allowedViews[(position + 1) % allowedViews.length]
        : event.key === 'ArrowLeft'
          ? allowedViews[(position - 1 + allowedViews.length) % allowedViews.length]
          : event.key === 'Home'
            ? allowedViews[0]
            : event.key === 'End'
              ? allowedViews[allowedViews.length - 1]
              : null;
    if (!destination) return;
    event.preventDefault();
    setView(destination.key);
    document.getElementById(`ss-inv-tab-${destination.key}`)?.focus();
  };
  const currentView = views.find(item => item.key === view)!;
  return (
    <div className="ss-inventory">
      <header className="ss-inv-heading">
        <div>
          <span className="ss-manager-eyebrow">STOCK OPERATIONS</span>
          <h1>Inventory</h1>
          <p>Review live stock records and carry out authorized changes safely.</p>
        </div>
        <div className="ss-inv-heading-actions">
          <span className="ss-inv-freshness" role="status">
            {reportStatus}
          </span>
          <TableButton
            variant="secondary"
            type="button"
            disabled={loading || busy}
            onClick={refresh}
          >
            <ManagerIcon name="refresh" size={16} />
            Refresh
          </TableButton>
          {canReceive ? (
            <TableButton
              variant="primary"
              type="button"
              disabled={stockPending || busy}
              onClick={() => openAction('receive', variant || undefined)}
            >
              <ManagerIcon name="plus" size={16} />
              Receive stock
            </TableButton>
          ) : null}
        </div>
      </header>
      {actionError ? <Notice tone="danger">{actionError}</Notice> : null}
      {feedback ? <Notice tone="success">{feedback}</Notice> : null}
      {pendingReady && pending ? (
        <Notice tone="warning">
          {'corrupt' in pending ? (
            <>
              <strong>Stock changes paused.</strong> The saved pending operation is unreadable or
              tab storage is unavailable. Reconcile inventory and restore storage before changing
              stock.
            </>
          ) : (
            <>
              <strong>Unresolved {pending.kind} request.</strong>{' '}
              {pending.kind === 'receipt' ? 'Variant' : 'Batch'} #{pending.entityId}, quantity{' '}
              {readable(pending.payload.quantity)}. The original key and payload remain stored in
              this tab. Do not submit another stock write until it is reconciled.
              <div className="ss-inv-banner-actions">
                <TableButton
                  variant="secondary"
                  type="button"
                  disabled={busy}
                  onClick={() => void sendAttempt(pending)}
                >
                  {busy ? 'Checking…' : 'Retry identical request'}
                </TableButton>
                <TableButton
                  variant="danger"
                  type="button"
                  disabled={busy}
                  onClick={discardAttempt}
                >
                  Discard after reconciliation
                </TableButton>
              </div>
            </>
          )}
        </Notice>
      ) : null}
      {statusUncertain ? (
        <Notice tone="warning">
          <strong>Batch status has not been confirmed.</strong> Check the current status for batch #
          {statusBatch} before attempting another status change.
          <div className="ss-inv-banner-actions">
            <TableButton
              type="button"
              variant="secondary"
              disabled={busy}
              onClick={() => void verifyStatus()}
            >
              Check current server status
            </TableButton>
          </div>
        </Notice>
      ) : null}
      <section className="ss-inv-lookup" aria-label="Selected inventory variant">
        <div className="ss-inv-lookup-head">
          <div>
            <h2>Choose a variant</h2>
            <p>
              Stock is tracked per variant, not per product. Select one to see availability and
              batches.
            </p>
          </div>
          {variant ? <StatusBadge label={`Variant #${variant}`} tone="info" /> : null}
        </div>
        <InventoryVariantPicker onSelect={selectVariant} disabled={busy} />
        <form className="ss-inv-manual-lookup" onSubmit={findVariant}>
          <label htmlFor="ss-inv-variant-id">Or enter a known variant ID</label>
          <div>
            <input
              id="ss-inv-variant-id"
              className="form-control"
              required
              inputMode="numeric"
              pattern="[1-9][0-9]*"
              value={lookup}
              onChange={event => setLookup(event.target.value)}
              placeholder="e.g. 123"
            />
            <TableButton variant="secondary" type="submit">
              Find variant
            </TableButton>
          </div>
        </form>
        <Link href="/manager/products" className="ss-inv-catalog-link">
          Browse product directory <ManagerIcon name="arrow" size={14} />
        </Link>
      </section>
      <div className="ss-inv-tabs-wrap">
        <div className="ss-inv-tabs" role="tablist" aria-label="Inventory views">
          {allowedViews.map(item => (
            <button
              type="button"
              key={item.key}
              id={`ss-inv-tab-${item.key}`}
              className="ss-inv-tab"
              role="tab"
              aria-selected={view === item.key}
              aria-controls={view === item.key ? `ss-inv-panel-${item.key}` : undefined}
              tabIndex={view === item.key ? 0 : -1}
              onKeyDown={event => chooseByKey(event, item.key)}
              onClick={() => setView(item.key)}
            >
              {item.name}
            </button>
          ))}
        </div>
      </div>
      <div
        role="tabpanel"
        id={`ss-inv-panel-${view}`}
        aria-labelledby={`ss-inv-tab-${view}`}
        tabIndex={0}
        className="ss-inv-view"
      >
        <div className="ss-inv-view-intro">
          <div>
            <h2>{currentView.name}</h2>
            <p>{currentView.description}</p>
          </div>
          {variant && view === 'batches' && canReceive ? (
            <TableButton
              variant="primary"
              type="button"
              disabled={stockPending || busy}
              onClick={() => openAction('receive', variant)}
            >
              <ManagerIcon name="plus" size={16} />
              Receive stock
            </TableButton>
          ) : null}
        </div>
        {view === 'overview' ? (
          <div className="ss-inv-overview">
            {!variant ? (
              <TableMessage
                title="Choose a variant to start"
                message="Search the catalog or enter its ID above to review server-reported stock and batches."
              />
            ) : (
              <>
                <ReportState
                  loading={availability.loading}
                  error={availability.error}
                  title="Availability"
                  onRetry={availability.refresh}
                />
                {!availability.loading && !availability.error && availability.data ? (
                  <div className="ss-inv-metrics">
                    {[
                      {
                        label: 'Available',
                        value: availability.data.available_quantity,
                        tone: 'success',
                      },
                      {
                        label: 'Quarantined',
                        value: availability.data.quarantined_quantity,
                        tone: 'warning',
                      },
                      {
                        label: 'Expired, unreconciled',
                        value: availability.data.expired_unreconciled_quantity,
                        tone: 'danger',
                      },
                      {
                        label: 'Next expiry',
                        value: readable(availability.data.next_expiry_date),
                        tone: 'neutral',
                      },
                    ].map(metric => (
                      <div
                        className={`ss-inv-metric ss-inv-metric-${metric.tone}`}
                        key={metric.label}
                      >
                        <span>{metric.label}</span>
                        <strong>{metric.value}</strong>
                        <small>Reported by FastAPI</small>
                      </div>
                    ))}
                  </div>
                ) : null}
              </>
            )}
            <div className="ss-inv-overview-panels">
              <Panel
                title="Current records"
                description="Counts come from the selected server query, not from locally calculated quantities."
              >
                <div className="ss-inv-summary-list">
                  <button type="button" onClick={() => setView('batches')} disabled={!variant}>
                    <span>Matching batches</span>
                    <strong>
                      {!variant
                        ? 'Choose variant'
                        : batches.loading
                          ? 'Checking…'
                          : batches.error
                            ? 'Unavailable'
                            : batches.data
                              ? batches.data.pagination.total_items
                              : 'Unavailable'}
                    </strong>
                    <ManagerIcon name="chevron" size={17} />
                  </button>
                  <button type="button" onClick={() => setView('alerts')}>
                    <span>Matching stock alerts</span>
                    <strong>
                      {alerts.loading
                        ? 'Checking…'
                        : alerts.error
                          ? 'Unavailable'
                          : alerts.data
                            ? alerts.data.pagination.total_items
                            : 'Unavailable'}
                    </strong>
                    <ManagerIcon name="chevron" size={17} />
                  </button>
                </div>
                <p className="ss-inv-muted">
                  Alert totals follow the active type, horizon and selected variant filters.
                </p>
              </Panel>
              <Panel
                title="Stock operations"
                description="Every change is validated and recorded by the backend."
              >
                <div className="ss-inv-action-stack">
                  {canReceive ? (
                    <TableButton
                      variant="secondary"
                      type="button"
                      disabled={stockPending || busy}
                      onClick={() => openAction('receive', variant || undefined)}
                    >
                      Receive stock <ManagerIcon name="arrow" size={16} />
                    </TableButton>
                  ) : null}
                  {canAdjust ? (
                    <TableButton
                      variant="secondary"
                      type="button"
                      disabled={stockPending || busy}
                      onClick={() => openAction('adjustment')}
                    >
                      Adjust an existing batch <ManagerIcon name="arrow" size={16} />
                    </TableButton>
                  ) : null}
                  {canReceive ? (
                    <TableButton
                      variant="secondary"
                      type="button"
                      disabled={stockPending || busy || statusUncertain}
                      onClick={() => openAction('status')}
                    >
                      Change batch status <ManagerIcon name="arrow" size={16} />
                    </TableButton>
                  ) : null}
                  {!canReceive && !canAdjust ? (
                    <p className="ss-inv-muted">
                      Your role can view inventory but cannot modify stock.
                    </p>
                  ) : null}
                </div>
              </Panel>
            </div>
          </div>
        ) : null}
        {view === 'batches' ? (
          <Panel
            title="Stock batches"
            description="Filter batch statuses and expiry; stock quantities are never calculated in the browser."
          >
            {!variant ? (
              <TableMessage
                title="Choose a variant first"
                message="Select a variant above to see its batches."
              />
            ) : (
              <>
                <div className="ss-inv-filters">
                  <SelectField
                    id="ss-inv-batch-filter"
                    label="Batch status"
                    value={batchFilter}
                    onChange={event => {
                      setBatchFilter(event.target.value);
                      setBatchPage(1);
                    }}
                  >
                    <option value="">All statuses</option>
                    {BATCH_STATUSES.map(kind => (
                      <option key={kind} value={kind}>
                        {nice(kind)}
                      </option>
                    ))}
                  </SelectField>
                  <FormField
                    id="ss-inv-expiry-filter"
                    label="Expiring before"
                    type="date"
                    value={expiringBefore}
                    onChange={event => {
                      setExpiringBefore(event.target.value);
                      setBatchPage(1);
                    }}
                  />
                  <TableButton
                    type="button"
                    variant="ghost"
                    onClick={() => {
                      setBatchFilter('');
                      setExpiringBefore('');
                      setBatchPage(1);
                    }}
                  >
                    Clear filters
                  </TableButton>
                </div>
                <InventoryReport
                  resource={batches}
                  title="Batches"
                  columns={batchColumns}
                  rowKey={row => row.id}
                  caption="Inventory batches"
                  emptyLabel="No batches match these filters."
                  onPageChange={setBatchPage}
                />
              </>
            )}
          </Panel>
        ) : null}
        {view === 'alerts' ? (
          <Panel
            title="Stock alerts"
            description="Warning types and quantities are returned by the inventory reporting API."
          >
            <div className="ss-inv-filters">
              <SelectField
                id="ss-inv-alert-kind"
                label="Alert type"
                value={alertsKind}
                onChange={event => {
                  setAlertsKind(event.target.value);
                  setAlertPage(1);
                }}
              >
                <option value="">All types</option>
                {ALERT_TYPES.map(kind => (
                  <option key={kind} value={kind}>
                    {nice(kind)}
                  </option>
                ))}
              </SelectField>
              <FormField
                id="ss-inv-alert-days"
                label="Days ahead (0–365)"
                type="number"
                min={0}
                max={365}
                step={1}
                value={daysAhead}
                onChange={event => {
                  setDaysAhead(event.target.value);
                  setAlertPage(1);
                }}
              />
              <TableButton
                type="button"
                variant="ghost"
                onClick={() => {
                  setAlertsKind('');
                  setDaysAhead('30');
                  setAlertPage(1);
                }}
              >
                Reset
              </TableButton>
            </div>
            {variant ? (
              <p className="ss-inv-muted">
                Showing alerts for variant #{variant}. Select a different variant above to change
                the scope.
              </p>
            ) : (
              <p className="ss-inv-muted">
                Showing alerts across all variants your role can access.
              </p>
            )}
            <InventoryReport
              resource={alerts}
              title="Alerts"
              columns={alertColumns}
              rowKey={row => `${row.kind}-${row.variant_id}-${row.batch_id ?? 'none'}`}
              caption="Inventory alerts"
              emptyLabel="No alerts match these filters."
              onPageChange={setAlertPage}
            />
          </Panel>
        ) : null}
        {view === 'movements' && canLedger ? (
          <Panel
            title="Stock movement ledger"
            description="Read-only entries from FastAPI. No manual ledger editing is available."
          >
            <div className="ss-inv-filters">
              <SelectField
                id="ss-inv-movement-kind"
                label="Movement type"
                value={movementKind}
                onChange={event => {
                  setMovementKind(event.target.value);
                  setMovementPage(1);
                }}
              >
                <option value="">All types</option>
                {MOVEMENT_TYPES.map(kind => (
                  <option key={kind} value={kind}>
                    {nice(kind)}
                  </option>
                ))}
              </SelectField>
              <TableButton
                type="button"
                variant="ghost"
                onClick={() => {
                  setMovementKind('');
                  setMovementPage(1);
                }}
              >
                Reset
              </TableButton>
            </div>
            <InventoryReport
              resource={movements}
              title="Movements"
              columns={movementColumns}
              rowKey={row => row.id}
              caption="Inventory stock movements"
              emptyLabel="No movements match these filters."
              onPageChange={setMovementPage}
            />
          </Panel>
        ) : null}
        {view === 'reconciliation' && canLedger ? (
          <Panel
            title="Reconciliation diagnostics"
            description="Read-only comparison of ledger balances and reservation records. Resolve discrepancies using authorized backend workflows."
          >
            <InventoryReport
              resource={reconciliation}
              title="Reconciliation"
              columns={reconColumns}
              rowKey={row => row.batch_id}
              caption="Inventory reconciliation"
              emptyLabel="No reconciliation records found."
              onPageChange={setReconPage}
              variant="detail"
            />
          </Panel>
        ) : null}
      </div>
      {dialog === 'receive' && canReceive ? (
        <FocusedDialog
          title="Receive new stock"
          description="Record a new batch for an existing product variant. The final quantity is validated by FastAPI."
          onClose={() => {
            if (!busy) setDialog(null);
          }}
          busy={busy}
        >
          <form
            className="ss-inv-dialog-form"
            onSubmit={event => void submitStock('receipt', event)}
          >
            <FormField
              id="ss-inv-receive-variant"
              label="Variant ID"
              required
              inputMode="numeric"
              pattern="[1-9][0-9]*"
              value={receiptVariant}
              disabled={stockPending || busy}
              onChange={event => setReceiptVariant(event.target.value)}
              hint="Use the product search on the inventory page to identify a variant."
            />
            <FormField
              id="ss-inv-receive-quantity"
              label="Quantity received"
              required
              inputMode="decimal"
              placeholder="0.001"
              value={receipt.quantity}
              disabled={stockPending || busy}
              onChange={event => setReceipt(form => ({ ...form, quantity: event.target.value }))}
            />
            <FormField
              id="ss-inv-receive-code"
              label="Batch code (optional)"
              maxLength={100}
              value={receipt.batch_code}
              disabled={stockPending || busy}
              onChange={event => setReceipt(form => ({ ...form, batch_code: event.target.value }))}
            />
            <FormField
              id="ss-inv-receive-expiry"
              label="Expiry date"
              type="date"
              value={receipt.expiry_date}
              disabled={stockPending || busy}
              onChange={event => setReceipt(form => ({ ...form, expiry_date: event.target.value }))}
            />
            <FormField
              id="ss-inv-receive-supplier"
              label="Supplier reference"
              maxLength={150}
              value={receipt.supplier_reference}
              disabled={stockPending || busy}
              onChange={event =>
                setReceipt(form => ({ ...form, supplier_reference: event.target.value }))
              }
            />
            <SelectField
              id="ss-inv-receive-status"
              label="Initial status"
              value={receipt.status}
              disabled={stockPending || busy}
              onChange={event => setReceipt(form => ({ ...form, status: event.target.value }))}
            >
              <option value="available">Available</option>
              <option value="quarantined">Quarantined</option>
            </SelectField>
            <p className="ss-inv-form-note">
              Up to three decimal places; whole-unit variants reject fractions. Expiry-tracked
              available lots require an expiry date. All validation remains server-authoritative.
            </p>
            <StockDialogActions
              busy={busy}
              blocked={stockPending || busy}
              error={actionError}
              label="Review and receive"
              pendingLabel="Submitting…"
              onClose={() => setDialog(null)}
            />
          </form>
        </FocusedDialog>
      ) : null}
      {dialog === 'adjustment' && canAdjust ? (
        <FocusedDialog
          title="Adjust batch stock"
          description="Changes to batch stock are recorded in the ledger, and may be irreversible."
          onClose={() => {
            if (!busy) setDialog(null);
          }}
          busy={busy}
        >
          <form
            className="ss-inv-dialog-form"
            onSubmit={event => void submitStock('adjustment', event)}
          >
            <FormField
              id="ss-inv-adjust-batch"
              label="Batch ID"
              required
              inputMode="numeric"
              pattern="[1-9][0-9]*"
              value={adjustBatch}
              disabled={stockPending || busy}
              onChange={event => setAdjustBatch(event.target.value)}
              hint="Choose Adjust on a batch row to fill this automatically."
            />
            <SelectField
              id="ss-inv-adjust-kind"
              label="Adjustment reason code"
              disabled={stockPending || busy}
              value={adjustment.movement_type}
              onChange={event =>
                setAdjustment(form => ({ ...form, movement_type: event.target.value }))
              }
            >
              {ADJUSTMENT_TYPES.map(kind => (
                <option key={kind} value={kind}>
                  {nice(kind)}
                </option>
              ))}
            </SelectField>
            <FormField
              id="ss-inv-adjust-quantity"
              label="Adjustment quantity"
              required
              inputMode="decimal"
              value={adjustment.quantity}
              disabled={stockPending || busy}
              onChange={event => setAdjustment(form => ({ ...form, quantity: event.target.value }))}
            />
            <TextareaField
              id="ss-inv-adjust-reason"
              label="Reason (3–500 characters)"
              required
              minLength={3}
              maxLength={500}
              value={adjustment.reason}
              disabled={stockPending || busy}
              rows={3}
              onChange={event => setAdjustment(form => ({ ...form, reason: event.target.value }))}
            />
            <p className="ss-inv-form-note">
              FastAPI checks reservations, available stock and permitted movement types. An explicit
              confirmation follows before the request is saved and sent.
            </p>
            <StockDialogActions
              busy={busy}
              blocked={stockPending || busy}
              error={actionError}
              label="Review adjustment"
              pendingLabel="Submitting…"
              onClose={() => setDialog(null)}
            />
          </form>
        </FocusedDialog>
      ) : null}
      {dialog === 'status' && canReceive ? (
        <FocusedDialog
          title="Change batch status"
          description="The backend checks allowed status transitions and existing reservations."
          onClose={() => {
            if (!busy) setDialog(null);
          }}
          busy={busy}
        >
          <form className="ss-inv-dialog-form" onSubmit={event => void submitStatus(event)}>
            <FormField
              id="ss-inv-status-batch"
              label="Batch ID"
              required
              inputMode="numeric"
              pattern="[1-9][0-9]*"
              value={statusBatch}
              disabled={stockPending || busy || statusUncertain}
              onChange={event => setStatusBatch(event.target.value)}
            />
            <SelectField
              id="ss-inv-status-choice"
              label="New status"
              value={batchStatus.status}
              disabled={stockPending || busy}
              onChange={event => setBatchStatus(form => ({ ...form, status: event.target.value }))}
            >
              {BATCH_STATUSES.map(kind => (
                <option key={kind} value={kind}>
                  {nice(kind)}
                </option>
              ))}
            </SelectField>
            <TextareaField
              id="ss-inv-status-reason"
              label="Reason (3–500 characters)"
              required
              minLength={3}
              maxLength={500}
              value={batchStatus.reason}
              disabled={stockPending || busy}
              rows={3}
              onChange={event => setBatchStatus(form => ({ ...form, reason: event.target.value }))}
            />
            {statusUncertain ? (
              <Notice tone="warning">
                The last request has an uncertain result. Verify the current server status before
                trying again.
              </Notice>
            ) : null}
            <StockDialogActions
              busy={busy}
              blocked={stockPending || busy || statusUncertain}
              error={actionError}
              label="Confirm status change"
              pendingLabel="Updating…"
              onClose={() => setDialog(null)}
            >
              {statusUncertain ? (
                <TableButton
                  type="button"
                  variant="secondary"
                  disabled={busy}
                  onClick={() => void verifyStatus()}
                >
                  Check server status
                </TableButton>
              ) : null}
            </StockDialogActions>
          </form>
        </FocusedDialog>
      ) : null}
    </div>
  );
}
