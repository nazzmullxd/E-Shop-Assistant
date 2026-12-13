'use client';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { useManagerAuth } from '@/features/auth/manager-auth-provider';
import { canManage, PERMISSIONS } from './workspace-access.ts';
import {
  DASHBOARD_METRICS,
  metricTotal,
  dashboardRecentOrders,
  dashboardStockAlerts,
  dashboardAlertLabel,
} from './dashboard.ts';
import { createManagerOrdersClient } from '@/features/orders/order-delivery-client.ts';
import { createCatalogAdminClient } from '@/features/catalog/catalog-admin-client.ts';
import { createInventoryClient } from '@/features/inventory/inventory-client.ts';
import { formatOrderDate, orderStatusLabel } from '@/features/orders/orders-client.ts';
import type { OrderStatus } from '@/features/orders/orders-client.ts';
import { ManagerIcon, type ManagerIconName } from './manager-icons';
import { Notice } from '@/components/states';

type MetricState = { key: string; total: number | null };
type RecentOrder = {
  id: number;
  number: string;
  status: OrderStatus;
  placedAt: string;
  total: string;
  currency: string;
};
type StockAlert = {
  kind: string;
  variantId: number;
  batchId: number | null;
  quantity: string | null;
  expiryDate: string | null;
  productLabel?: string;
  batchLabel?: string;
};
type PanelState<T> = { loading: boolean; data: T[]; error: string };
const emptyPanel = <T,>(): PanelState<T> => ({ loading: true, data: [], error: '' });
const icons: Record<string, ManagerIconName> = {
  products: 'box',
  categories: 'layers',
  orders: 'clipboard',
  alerts: 'alert',
};
const compactNumber = new Intl.NumberFormat('en-BD');

export function ManagerDashboard() {
  const { user, status, permissions, session } = useManagerAuth();
  const permissionKey = permissions.join('|');
  const canOrders = canManage(user, permissions, PERMISSIONS.orders);
  const canInventory = canManage(user, permissions, PERMISSIONS.inventory);
  const canCatalog = canManage(user, permissions, PERMISSIONS.catalog);
  const [counts, setCounts] = useState<MetricState[]>([]);
  const [loading, setLoading] = useState(true);
  const [orders, setOrders] = useState<PanelState<RecentOrder>>(emptyPanel);
  const [alerts, setAlerts] = useState<PanelState<StockAlert>>(emptyPanel);
  const [reload, setReload] = useState(0);
  const [checkedAt, setCheckedAt] = useState('');
  /* eslint-disable react-hooks/set-state-in-effect -- Start permission-scoped dashboard requests and clear results from the previous actor. */
  useEffect(() => {
    let active = true;
    if (status !== 'authenticated' || !user) {
      setCounts([]);
      setOrders(emptyPanel());
      setAlerts(emptyPanel());
      setLoading(false);
      return;
    }
    const selected = DASHBOARD_METRICS.filter(metric =>
      canManage(user, permissions, metric.permission)
    );
    setLoading(true);
    setCounts([]);
    setCheckedAt('');
    setOrders({ loading: canOrders, data: [], error: '' });
    setAlerts({ loading: canInventory, data: [], error: '' });
    void Promise.all(
      selected.map(async (metric): Promise<MetricState> => {
        try {
          const result = await session.request(metric.path);
          return { key: metric.key, total: metricTotal(result) };
        } catch {
          return { key: metric.key, total: null };
        }
      })
    ).then(values => {
      if (active) {
        setCounts(values);
        setLoading(false);
        setCheckedAt(
          new Date().toLocaleTimeString('en-BD', { hour: 'numeric', minute: '2-digit' })
        );
      }
    });
    if (canOrders) {
      const api = createManagerOrdersClient(session, () => session.snapshot().permissions);
      void api
        .list({ page: 1 })
        .then(page => dashboardRecentOrders(page))
        .then(data => {
          if (active) setOrders({ loading: false, data, error: '' });
        })
        .catch(() => {
          if (active) {
            setOrders({ loading: false, data: [], error: 'Recent orders could not be loaded.' });
          }
        });
    }
    if (canInventory) {
      const api = createInventoryClient(session, () => session.snapshot().permissions);
      void api
        .alerts({ page: 1, per_page: 20, days_ahead: 30 })
        .then(page => dashboardStockAlerts(page))
        .then(async data => {
          if (active) setAlerts({ loading: false, data, error: '' });
          if (!data.length || !active) return;
          const labels = new Map<number, string>();
          const batchLabels = new Map<number, string>();
          await Promise.all([
            canCatalog
              ? createCatalogAdminClient(session, () => session.snapshot().permissions)
                  .products({ page: 1, page_size: 100 })
                  .then(page => {
                    for (const product of page.data) {
                      for (const variant of product.variants) {
                        labels.set(variant.id, `${product.name} · ${variant.variant_name}`);
                      }
                    }
                  })
                  .catch(() => {})
              : Promise.resolve(),
            ...Array.from(
              new Set(data.flatMap(alert => (alert.batchId === null ? [] : [alert.batchId])))
            ).map(id =>
              api
                .batch(id)
                .then(batch => {
                  if (batch.batch_code) batchLabels.set(id, batch.batch_code);
                })
                .catch(() => {})
            ),
          ]);
          if (active) {
            setAlerts({
              loading: false,
              error: '',
              data: data.map(alert => ({
                ...alert,
                productLabel: labels.get(alert.variantId),
                batchLabel: alert.batchId === null ? undefined : batchLabels.get(alert.batchId),
              })),
            });
          }
        })
        .catch(() => {
          if (active) {
            setAlerts({ loading: false, data: [], error: 'Inventory alerts could not be loaded.' });
          }
        });
    }
    return () => {
      active = false;
    };
    // permissionKey reruns data reads when effective backend permissions change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status, user?.id, session, permissionKey, reload]);
  /* eslint-enable react-hooks/set-state-in-effect */
  if (status !== 'authenticated') return null;
  const metrics = DASHBOARD_METRICS.filter(metric =>
    canManage(user, permissions, metric.permission)
  );
  return (
    <div className="ss-manager-dashboard">
      <header className="ss-manager-dashboard-heading">
        <div>
          <span className="ss-manager-eyebrow">MANAGER OVERVIEW</span>
          <h1>Operations dashboard</h1>
          <p>Monitor catalog, orders and inventory from your authorized workspace.</p>
        </div>
        <div className="ss-manager-dashboard-heading-actions">
          {checkedAt ? (
            <span className="ss-manager-last-checked">
              <span className="ss-manager-online-dot" />
              Checked at {checkedAt}
            </span>
          ) : null}
          <button
            className="ss-manager-refresh"
            type="button"
            onClick={() => setReload(n => n + 1)}
            disabled={loading}
          >
            <ManagerIcon name="refresh" size={17} />
            {loading ? 'Refreshing…' : 'Refresh data'}
          </button>
        </div>
      </header>
      <section
        aria-labelledby="ss-manager-metrics-heading"
        className="ss-manager-dashboard-section"
      >
        <div className="ss-manager-section-head">
          <h2 id="ss-manager-metrics-heading">At a glance</h2>
          <span>Current backend totals</span>
        </div>
        {metrics.length ? (
          <div className="ss-manager-metric-grid" aria-busy={loading}>
            {metrics.map(metric => {
              const value = counts.find(item => item.key === metric.key)?.total;
              return (
                <Link key={metric.key} href={metric.href} className="ss-manager-metric-card">
                  <div className="ss-manager-metric-top">
                    <span className={`ss-manager-metric-icon ss-manager-metric-${metric.key}`}>
                      <ManagerIcon name={icons[metric.key] ?? 'grid'} size={20} />
                    </span>
                    <ManagerIcon name="arrow" size={17} className="ss-manager-metric-arrow" />
                  </div>
                  <div className="ss-manager-metric-value" aria-live="polite">
                    {loading ? (
                      <span className="ss-manager-metric-placeholder" aria-label="Loading" />
                    ) : value == null ? (
                      <span className="ss-manager-metric-unavailable">Unavailable</span>
                    ) : (
                      compactNumber.format(value)
                    )}
                  </div>
                  <span className="ss-manager-metric-label">{metric.label}</span>
                  <span className="ss-manager-metric-note">Open {metric.label.toLowerCase()}</span>
                </Link>
              );
            })}
          </div>
        ) : (
          <div className="ss-manager-empty-panel">
            You do not currently have permission to view catalog, order or inventory totals.
          </div>
        )}
        {!loading && counts.some(row => row.total === null) ? (
          <div className="ss-manager-metric-warning">
            <Notice tone="warning">
              Some totals are unavailable. Refresh to retry; missing values are never interpreted as
              zero.
            </Notice>
          </div>
        ) : null}
      </section>
      <div className="ss-manager-dashboard-panels">
        {canOrders ? (
          <section className="ss-manager-panel" aria-labelledby="ss-manager-orders-heading">
            <div className="ss-manager-panel-header">
              <div>
                <span className="ss-manager-panel-kicker">ORDER ACTIVITY</span>
                <h2 id="ss-manager-orders-heading">Recent orders</h2>
                <p>Latest customer orders</p>
              </div>
              <Link href="/manager/orders" className="ss-manager-panel-link">
                View orders <ManagerIcon name="arrow" size={16} />
              </Link>
            </div>
            {orders.loading ? (
              <div className="ss-manager-panel-pending" role="status">
                Loading recent orders…
              </div>
            ) : orders.error ? (
              <div className="ss-manager-panel-message" role="alert">
                {orders.error}
                <button type="button" onClick={() => setReload(n => n + 1)}>
                  Try again
                </button>
              </div>
            ) : orders.data.length ? (
              <div className="ss-manager-recent-list">
                {orders.data.map(order => (
                  <Link
                    className="ss-manager-recent-order"
                    key={order.id}
                    href={`/manager/orders/${order.id}`}
                  >
                    <span className="ss-manager-order-bullet">
                      <ManagerIcon name="clipboard" size={18} />
                    </span>
                    <span className="ss-manager-recent-primary">
                      <strong>{order.number}</strong>
                      <small>{formatOrderDate(order.placedAt)}</small>
                    </span>
                    <span className="ss-manager-recent-right">
                      <span className={`ss-manager-status-chip ss-manager-status-${order.status}`}>
                        {orderStatusLabel(order.status)}
                      </span>
                      <small>
                        {order.total} {order.currency}
                      </small>
                    </span>
                    <ManagerIcon name="chevron" size={15} className="ss-manager-row-arrow" />
                  </Link>
                ))}
              </div>
            ) : (
              <div className="ss-manager-panel-empty">
                <ManagerIcon name="clipboard" size={24} />
                <strong>No orders yet</strong>
                <p>Customer orders will appear here when they are placed.</p>
              </div>
            )}
          </section>
        ) : null}
        {canInventory ? (
          <section className="ss-manager-panel" aria-labelledby="ss-manager-alert-heading">
            <div className="ss-manager-panel-header">
              <div>
                <span className="ss-manager-panel-kicker">INVENTORY MONITORING</span>
                <h2 id="ss-manager-alert-heading">Stock attention</h2>
                <p>Reported stock alerts, next 30 days</p>
              </div>
              <Link href="/manager/inventory" className="ss-manager-panel-link">
                View inventory <ManagerIcon name="arrow" size={16} />
              </Link>
            </div>
            {alerts.loading ? (
              <div className="ss-manager-panel-pending" role="status">
                Loading inventory alerts…
              </div>
            ) : alerts.error ? (
              <div className="ss-manager-panel-message" role="alert">
                {alerts.error}
                <button type="button" onClick={() => setReload(n => n + 1)}>
                  Try again
                </button>
              </div>
            ) : alerts.data.length ? (
              <div className="ss-manager-alert-list">
                {alerts.data.map((alert, index) => (
                  <Link
                    key={`${alert.kind}-${alert.variantId}-${alert.batchId ?? 'none'}-${index}`}
                    href={`/manager/inventory?variant_id=${alert.variantId}`}
                    className="ss-manager-alert-item"
                  >
                    <span className={`ss-manager-alert-icon ss-manager-alert-${alert.kind}`}>
                      <ManagerIcon name="alert" size={17} />
                    </span>
                    <span className="ss-manager-alert-details">
                      <strong>{dashboardAlertLabel(alert.kind)}</strong>
                      <small>
                        {alert.productLabel || `Product option #${alert.variantId}`}
                        {alert.batchId !== null
                          ? ` · Batch ${alert.batchLabel || `#${alert.batchId}`}`
                          : ''}
                      </small>
                    </span>
                    <span className="ss-manager-alert-extra">
                      {alert.quantity !== null ? <small>Qty {alert.quantity}</small> : null}
                      {alert.expiryDate ? <small>Expires {alert.expiryDate}</small> : null}
                    </span>
                    <ManagerIcon name="chevron" size={15} className="ss-manager-row-arrow" />
                  </Link>
                ))}
              </div>
            ) : (
              <div className="ss-manager-panel-empty">
                <ManagerIcon name="check" size={24} />
                <strong>No active alerts returned</strong>
                <p>No matching inventory alerts were reported for the selected 30-day horizon.</p>
              </div>
            )}
          </section>
        ) : null}
        {!canOrders && !canInventory ? (
          <section className="ss-manager-panel ss-manager-panel-wide">
            <div className="ss-manager-panel-header">
              <div>
                <h2>Available workspace</h2>
                <p>Access is based on your effective staff permissions.</p>
              </div>
            </div>
            <div className="ss-manager-panel-empty">
              <ManagerIcon name="lock" size={24} />
              <strong>Limited access</strong>
              <p>
                Use the sections you are authorized to manage. Contact an administrator for
                additional access.
              </p>
            </div>
          </section>
        ) : null}
      </div>
      <section className="ss-manager-quick-section" aria-labelledby="ss-manager-quick-heading">
        <div className="ss-manager-section-head">
          <h2 id="ss-manager-quick-heading">Quick access</h2>
          <span>Frequently used workspaces</span>
        </div>
        <div className="ss-manager-quick-grid">
          {canCatalog ? (
            <Link href="/manager/products" className="ss-manager-quick-link">
              <span>
                <ManagerIcon name="box" size={19} />
              </span>
              <strong>Manage products</strong>
              <ManagerIcon name="chevron" size={16} />
            </Link>
          ) : null}
          {canInventory ? (
            <Link href="/manager/inventory" className="ss-manager-quick-link">
              <span>
                <ManagerIcon name="warehouse" size={19} />
              </span>
              <strong>Review inventory</strong>
              <ManagerIcon name="chevron" size={16} />
            </Link>
          ) : null}
          {canOrders ? (
            <Link href="/manager/orders" className="ss-manager-quick-link">
              <span>
                <ManagerIcon name="clipboard" size={19} />
              </span>
              <strong>Process orders</strong>
              <ManagerIcon name="chevron" size={16} />
            </Link>
          ) : null}
          {canManage(user, permissions, PERMISSIONS.delivery) ? (
            <Link href="/manager/delivery" className="ss-manager-quick-link">
              <span>
                <ManagerIcon name="truck" size={19} />
              </span>
              <strong>Delivery operations</strong>
              <ManagerIcon name="chevron" size={16} />
            </Link>
          ) : null}
          {!canCatalog &&
          !canInventory &&
          !canOrders &&
          !canManage(user, permissions, PERMISSIONS.delivery) ? (
            <p className="ss-manager-quick-empty">
              No operational shortcuts are available for this account.
            </p>
          ) : null}
        </div>
      </section>
      <p className="ss-manager-data-footnote">
        <ManagerIcon name="lock" size={15} /> Counts, order statuses and inventory alerts reflect
        the latest retrieved records.
      </p>
    </div>
  );
}
