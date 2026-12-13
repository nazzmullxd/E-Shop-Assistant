import { includesCode } from './code.mjs';
import { readStyle, assertStyleOrder } from './styles.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import {
  MANAGER_LINKS,
  PERMISSIONS,
  canManage,
  MANAGER_SECTIONS,
  managerPageInfo,
  activeManagerLink,
  managerInitials,
} from '../src/features/workspace/workspace-access.ts';
import {
  dashboardRecentOrders,
  dashboardStockAlerts,
  dashboardAlertLabel,
} from '../src/features/workspace/dashboard.ts';
const read = async path => readFile(new URL(`../${path}`, import.meta.url), 'utf8');
const staff = { id: 1, role: 'manager' };

test('sidebar sections cover exactly the existing authorized route matrix', () => {
  assert.deepEqual(
    MANAGER_SECTIONS.flatMap(s => s.items.map(i => i.href)),
    MANAGER_LINKS.map(l => l.href)
  );
  const catalogOnly = MANAGER_LINKS.filter(l =>
    canManage(staff, [PERMISSIONS.catalog], l.permission)
  );
  assert.deepEqual(
    catalogOnly.map(l => l.href),
    ['/manager', '/manager/categories', '/manager/products', '/manager/security']
  );
  assert.deepEqual(
    MANAGER_LINKS.filter(l => canManage({ role: 'customer' }, [PERMISSIONS.catalog], l.permission)),
    []
  );
});
test('breadcrumbs and active route work for both listing and child pages', () => {
  assert.equal(managerPageInfo('/manager').title, 'Overview');
  assert.deepEqual(managerPageInfo('/manager/orders/132'), {
    title: 'Order details',
    parent: 'Orders',
    href: '/manager/orders',
  });
  assert.deepEqual(managerPageInfo('/manager/products/6'), {
    title: 'Product details',
    parent: 'Products',
    href: '/manager/products',
  });
  assert.equal(activeManagerLink('/manager/products/6', '/manager/products'), true);
  assert.equal(activeManagerLink('/manager/products/6', '/manager'), false);
  assert.equal(activeManagerLink('/manager/orders', '/manager/products'), false);
  assert.equal(managerInitials('Test Employee'), 'TE');
  assert.equal(managerInitials(''), 'ST');
});
test('recent orders project only existing server response fields', () => {
  const page = {
    data: [
      {
        id: 23,
        order_number: 'ORD-023',
        status: 'pending',
        created_at: '2026-11-22T01:00:00+06:00',
        total_amount: '100.00',
        currency: 'BDT',
        customer_id: 5,
        recipient_phone: 'PRIVATE',
      },
    ],
  };
  assert.deepEqual(dashboardRecentOrders(page), [
    {
      id: 23,
      number: 'ORD-023',
      status: 'pending',
      placedAt: '2026-11-22T01:00:00+06:00',
      total: '100.00',
      currency: 'BDT',
    },
  ]);
  assert.ok(!JSON.stringify(dashboardRecentOrders(page)).includes('PRIVATE'));
  assert.deepEqual(dashboardRecentOrders({ data: [] }), []);
  assert.throws(() => dashboardRecentOrders({ data: null }));
});
test('stock attention renders only validated backend records', () => {
  const sample = {
    kind: 'expiring',
    variant_id: 12,
    batch_id: null,
    quantity: '3.000',
    expiry_date: '2026-12-01',
  };
  assert.deepEqual(dashboardStockAlerts({ data: [sample] }), [
    { kind: 'expiring', variantId: 12, batchId: null, quantity: '3.000', expiryDate: '2026-12-01' },
  ]);
  assert.equal(dashboardAlertLabel('expiring'), 'Expiring soon');
  for (const bad of [
    { ...sample, variant_id: '12' },
    { ...sample, kind: 'sale' },
    { ...sample, quantity: 3.2 },
    { ...sample, batch_id: 0 },
  ]) {
    assert.throws(() => dashboardStockAlerts({ data: [bad] }));
  }
});
test('shell respects auth guard and includes responsive drawer with focus/escape handling', async () => {
  const shell = await read('src/features/workspace/manager-shell.tsx');
  assert.match(
    shell,
    /MANAGER_LINKS\.filter\(link\s*=>\s*canManage\(user,\s*permissions,\s*link\.permission\)\)/
  );
  assert.match(shell, /requiredManagerPermission\(pathname\)/);
  assert.match(shell, /session\s*\.revalidate\(\)/);
  assert.match(shell, /managerLoginHref\(pathname\)/);
  assert.match(shell, /status\s*===\s*'unavailable'/);
  assert.match(shell, /aria-current=/);
  for (const label of [
    'aria-expanded={drawerOpen}',
    'aria-controls="ss-manager-sidebar"',
    'Escape',
    "event.key==='Tab'",
    'aria-label="Manager sections"',
    'ss-manager-sidebar-collapse',
    'ss-manager-drawer-scrim',
    'ss-manager-topbar',
  ]) {
    assert.ok(includesCode(shell, label), label);
  }
  assert.match(shell, /session\.logout\(\)/);
  assert.doesNotMatch(shell, /localStorage\.setItem\([^,]+,\s*(?:session|token|user)/);
});
test('dashboard reads only real server-authorized counts and validated existing reports', async () => {
  const dash = await read('src/features/workspace/manager-dashboard.tsx');
  assert.match(dash, /session\.request\(metric\.path\)/);
  assert.match(dash, /metricTotal\(result\)/);
  assert.match(dash, /createManagerOrdersClient/);
  assert.match(dash, /createInventoryClient/);
  assert.match(dash, /dashboardRecentOrders\(page\)/);
  assert.match(dash, /dashboardStockAlerts\(page\)/);
  assert.match(dash, /canManage\(user,\s*permissions,\s*metric\.permission\)/);
  assert.match(dash, /Unavailable/);
  assert.doesNotMatch(dash, /(?:Revenue|Profit|Total sales|Conversion rate|Mock trends|fake KPI)/i);
});
test('scoped CSS supports desktop compact mode, mobile drawer, reduced motion', async () => {
  const css = readStyle('manager-workspace.css');
  assertStyleOrder('auth.css', 'manager-workspace.css');
  for (const selector of [
    '.ss-manager-workspace',
    '.ss-manager-compact',
    '.ss-manager-drawer-open',
    '.ss-manager-topbar',
    '.ss-manager-metric-grid',
    '.ss-manager-status-chip',
    '@media(max-width:900px)',
    '@media(max-width:600px)',
    'prefers-reduced-motion',
  ]) {
    assert.ok(includesCode(css, selector), selector);
  }
  assert.doesNotMatch(css, /@import|url\(https?:\/\//i);
});
