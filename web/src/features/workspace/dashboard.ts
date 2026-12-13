import type { AdminPage, ManagerOrderSummary } from '../orders/order-delivery-client.ts';
import type { OrderStatus } from '../orders/orders-client.ts';
import { isPositiveId } from '../../lib/wire-validation.ts';
import { PERMISSIONS } from './workspace-access.ts';
export type DashboardMetric = {
  readonly key: string;
  readonly label: string;
  readonly permission: string;
  readonly href: string;
  readonly path: string;
};
export const DASHBOARD_METRICS: readonly DashboardMetric[] = Object.freeze([
  {
    key: 'products',
    label: 'Products',
    permission: PERMISSIONS.catalog,
    href: '/manager/products',
    path: '/admin/catalog/products?page=1&page_size=1',
  },
  {
    key: 'categories',
    label: 'Categories',
    permission: PERMISSIONS.catalog,
    href: '/manager/categories',
    path: '/admin/catalog/categories?page=1&page_size=1',
  },
  {
    key: 'orders',
    label: 'Orders',
    permission: PERMISSIONS.orders,
    href: '/manager/orders',
    path: '/admin/orders?page=1&page_size=1',
  },
  {
    key: 'alerts',
    label: 'Inventory alerts',
    permission: PERMISSIONS.inventory,
    href: '/manager/inventory',
    path: '/admin/inventory/alerts?page=1&per_page=1',
  },
]);
export function metricTotal(payload: unknown): number | null {
  const count = (payload as { pagination?: { total_items?: unknown } } | null)?.pagination
    ?.total_items;
  return typeof count === 'number' && Number.isSafeInteger(count) && count >= 0 ? count : null;
}

export type DashboardOrder = {
  id: number;
  number: string;
  status: OrderStatus;
  placedAt: string;
  total: string;
  currency: string;
};
export type DashboardAlert = {
  kind: string;
  variantId: number;
  batchId: number | null;
  quantity: string | null;
  expiryDate: string | null;
};
/** Strictly display existing validated backend records; never calculate business metrics. */
const kinds = new Set(['low_stock', 'expiring', 'expired', 'quarantined']);
export function dashboardRecentOrders(
  page: AdminPage<ManagerOrderSummary>,
  limit: number = 5
): DashboardOrder[] {
  if (!page || !Array.isArray(page.data)) throw new TypeError('Invalid order page.');
  return page.data.slice(0, limit).map(order => ({
    id: order.id,
    number: order.order_number,
    status: order.status,
    placedAt: order.created_at,
    total: order.total_amount,
    currency: order.currency,
  }));
}
export function dashboardStockAlerts(
  page: { data: unknown[] },
  limit: number = 5
): DashboardAlert[] {
  if (!page || !Array.isArray(page.data)) throw new TypeError('Invalid alert page.');
  return page.data.slice(0, limit).map(raw => {
    const row = raw as {
      kind: string;
      variant_id: unknown;
      batch_id: unknown;
      quantity: unknown;
      expiry_date: unknown;
    } | null;
    if (
      !row ||
      !kinds.has(row.kind) ||
      !isPositiveId(row.variant_id) ||
      !(row.batch_id === null || isPositiveId(row.batch_id)) ||
      !(row.quantity === null || typeof row.quantity === 'string') ||
      !(row.expiry_date === null || typeof row.expiry_date === 'string')
    ) {
      throw new TypeError('Invalid inventory alert record.');
    }
    return {
      kind: row.kind,
      variantId: row.variant_id,
      batchId: row.batch_id,
      quantity: row.quantity,
      expiryDate: row.expiry_date,
    };
  });
}
export const dashboardAlertLabel = (kind: string): string =>
  (
    ({
      low_stock: 'Low stock',
      expiring: 'Expiring soon',
      expired: 'Expired stock',
      quarantined: 'Quarantined',
    }) as Record<string, string>
  )[kind] ?? 'Inventory alert';
