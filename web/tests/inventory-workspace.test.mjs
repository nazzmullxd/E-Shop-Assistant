import { includesCode, indexOfCode } from './code.mjs';
import { readStyle, assertStyleOrder } from './styles.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import {
  INVENTORY_PERMISSIONS,
  newStockAttempt,
  readPendingStock,
  writePendingStock,
  validatedStockAttempt,
} from '../src/features/inventory/inventory-client.ts';
const source = async file => readFile(resolve(process.cwd(), file), 'utf8');

test('inventory uses five separate views in one existing route, with permission-filtered ledger tabs', async () => {
  const panel = await source('src/features/inventory/inventory-panel.tsx');
  const page = await source('src/app/manager/(workspace)/inventory/page.tsx');
  for (const view of ['overview', 'batches', 'alerts', 'movements', 'reconciliation']) {
    assert.ok(includesCode(panel, `key:'${view}'`), `${view} missing`);
  }
  assert.match(panel, /role="tablist"/);
  assert.match(panel, /role="tabpanel"/);
  assert.match(panel, /ArrowRight/);
  assert.match(panel, /ArrowLeft/);
  assert.match(panel, /tabIndex=\{view\s*===\s*item.key\s*\?\s*0\s*:\s*-1\}/);
  assert.match(panel, /canLedger\s*\|\|\s*!\['movements',\s*'reconciliation'\]/);
  assert.match(page, /<InventoryPanel initialVariantId=/);
  assert.doesNotMatch(panel, /api\/v1\/admin\/inventory\/new-route/);
});
test('reuses shared tables, pagination, and explicit loading/error states', async () => {
  const panel = await source('src/features/inventory/inventory-panel.tsx');
  for (const marker of [
    'DataTable',
    'TablePager',
    'TableMessage',
    'StatusBadge',
    'ReportState',
    'page.total_items',
    'setBatchPage',
    'setAlertPage',
    'setMovementPage',
    'setReconPage',
  ]) {
    assert.ok(includesCode(panel, marker), `${marker} missing`);
  }
  for (const report of ['availability', 'batches', 'alerts', 'movements', 'reconciliation']) {
    if (report === 'availability') {
      assert.ok(includesCode(panel, `loading={${report}.loading} error={${report}.error}`));
      assert.ok(includesCode(panel, `onRetry={${report}.refresh}`));
    } else {
      assert.ok(includesCode(panel, `<InventoryReport resource={${report}}`));
    }
  }
  assert.match(panel, /onRetry=\{refresh\}/);
});
test('displays server reported quantities and does not invent stock or charts', async () => {
  const panel = await source('src/features/inventory/inventory-panel.tsx');
  for (const value of [
    'available_quantity',
    'quarantined_quantity',
    'expired_unreconciled_quantity',
    'next_expiry_date',
    'remaining_quantity',
    'quantity_delta',
    'reserved_quantity',
    'stale_reserved_quantity',
  ]) {
    assert.ok(includesCode(panel, value));
  }
  assert.doesNotMatch(panel, /(?:available_quantity|remaining_quantity)\s*[+*/-]/);
  assert.doesNotMatch(panel, /Math\.random\(|fakeStock|mockRevenue|chartData/);
});
test('product and variant selection uses catalog API permissions with exact ID fallback', async () => {
  const picker = await source('src/features/inventory/inventory-variant-picker.tsx');
  const panel = await source('src/features/inventory/inventory-panel.tsx');
  assert.match(picker, /CATALOG_PERMISSIONS\.read/);
  assert.match(picker, /createCatalogAdminClient/);
  assert.match(picker, /page_size:\s*20/);
  assert.match(picker, /item\.variants\.map/);
  assert.match(picker, /onSelect\(variant\.id\)/);
  assert.match(panel, /inventoryId\(lookup\)/);
  assert.match(panel, /router\.replace\(`\/manager\/inventory\?variant_id=/);
});
test('operational dialogs remain permission gated and confirm all stock writes', async () => {
  const panel = await source('src/features/inventory/inventory-panel.tsx');
  for (const marker of [
    'FocusedDialog',
    "submitStock('receipt'",
    "submitStock('adjustment'",
    'submitStatus(event)',
    'canReceive',
    'canAdjust',
    'window.confirm',
    'review and receive',
    'statusUncertain',
  ]) {
    assert.ok(panel.toLowerCase().includes(marker.toLowerCase()), `${marker} missing`);
  }
  assert.match(panel, /disabled=\{stockPending\s*\|\|\s*busy\}/);
  assert.match(panel, /statusUncertain\)\s*return/);
});
test('continues tab-scoped exact-key retry and fail-closed pending stock handling', async () => {
  const panel = await source('src/features/inventory/inventory-panel.tsx');
  for (const marker of [
    'readPendingStock',
    'writePendingStock',
    'clearPendingStock',
    'sendAttempt(pending)',
    'discardAttempt',
    'stockPending',
    'pendingReady',
    'result.replayed',
    'sessionStorage',
  ]) {
    assert.ok(includesCode(panel, marker));
  }
  assert.ok(
    indexOfCode(panel, 'writePendingStock(stockStore(),attempt)') <
      indexOfCode(panel, 'await sendAttempt(attempt)')
  );
  assert.match(panel, /The request may have committed/);
  assert.match(panel, /Check current server status/);
  assert.doesNotMatch(panel, /\blocalStorage\b|dangerouslySetInnerHTML|\bfetch\(/);
  assert.equal(INVENTORY_PERMISSIONS.receive, 'inventory.batches.manage');
});
test('saved stock attempt keeps the same canonical payload and idempotency key', () => {
  const attempt = newStockAttempt(
    'receipt',
    15,
    8,
    {
      quantity: '2.500',
      batch_code: 'BATCH05',
      expiry_date: '',
      supplier_reference: 'Supplier',
      status: 'available',
    },
    'stock-00000000-0000-4000-8000-000000000000'
  );
  const entries = new Map();
  const store = {
    getItem: key => entries.get(key) ?? null,
    setItem: (key, value) => entries.set(key, value),
    removeItem: key => entries.delete(key),
  };
  writePendingStock(store, attempt);
  const restored = readPendingStock(store, 15);
  assert.deepEqual(restored, validatedStockAttempt(attempt));
  assert.equal(restored.key, attempt.key);
  assert.equal(restored.payload.quantity, '2.500');
});
test('inventory styles follow catalog styles and support reduced motion and focus-visible', async () => {
  const css = readStyle('manager-workspace.css');
  assertStyleOrder('manager-workspace.css', 'manager-workspace.css');
  for (const marker of [
    '.ss-inventory',
    'ss-inv-tabs',
    'ss-inv-metrics',
    'ss-inv-overview-panels',
    'ss-inv-search-results',
    '@media(max-width:580px)',
    'focus-visible',
    'prefers-reduced-motion',
  ]) {
    assert.ok(includesCode(css, marker));
  }
});
test('stock ID controls and reason fields retain validation constraints', async () => {
  const panel = await source('src/features/inventory/inventory-panel.tsx');
  assert.match(panel, /pattern="\[1-9\]\[0-9\]\*"/);
  assert.match(panel, /minLength=\{3\}\s* maxLength=\{500\}/);
  assert.match(panel, /ADJUSTMENT_TYPES\.map/);
  assert.match(panel, /BATCH_STATUSES\.map/);
  assert.match(panel, /ALERT_TYPES\.map/);
  assert.match(panel, /MOVEMENT_TYPES\.map/);
});
