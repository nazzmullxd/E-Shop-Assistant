import { readStyleSection, assertStyleOrder } from './style-sections.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {INVENTORY_PERMISSIONS,newStockAttempt,readPendingStock,writePendingStock,validatedStockAttempt} from '../src/lib/manager/inventory-client.ts';
const source=async file=>readFile(resolve(process.cwd(),file),'utf8');

test('UI05 inventory uses five separate views in one existing route, with permission-filtered ledger tabs',async()=>{
  const panel=await source('src/components/manager/inventory-panel.tsx');
  const page=await source('src/app/manager/(workspace)/inventory/page.tsx');
  for(const view of ['overview','batches','alerts','movements','reconciliation'])assert.ok(panel.includes(`key:'${view}'`),`${view} missing`);
  assert.match(panel,/role="tablist"/);assert.match(panel,/role="tabpanel"/);
  assert.match(panel,/ArrowRight/);assert.match(panel,/ArrowLeft/);assert.match(panel,/tabIndex=\{view===item.key\?0:-1\}/);
  assert.match(panel,/canLedger\|\|!\['movements','reconciliation'\]/);
  assert.match(page,/<InventoryPanel initialVariantId=/);
  assert.doesNotMatch(panel,/api\/v1\/admin\/inventory\/new-route/);
});
test('UI05 reuses UI03 real tables, pagination, and explicit loading/error states',async()=>{
  const panel=await source('src/components/manager/inventory-panel.tsx');
  for(const marker of ['DataTable','TablePager','TableMessage','StatusBadge','ReportState','page.total_items','setBatchPage','setAlertPage','setMovementPage','setReconPage'])assert.ok(panel.includes(marker),`${marker} missing`);
  for(const report of ['availability','batches','alerts','movements','reconciliation']){
    if(report==='availability'){
      assert.ok(panel.includes(`loading={${report}.loading} error={${report}.error}`));
      assert.ok(panel.includes(`onRetry={${report}.refresh}`));
    }else assert.ok(panel.includes(`<InventoryReport resource={${report}}`));
  }
  assert.match(panel,/onRetry=\{refresh\}/);
});
test('UI05 displays server reported quantities and does not invent stock or charts',async()=>{
  const panel=await source('src/components/manager/inventory-panel.tsx');
  for(const value of ['available_quantity','quarantined_quantity','expired_unreconciled_quantity','next_expiry_date','remaining_quantity','quantity_delta','reserved_quantity','stale_reserved_quantity'])assert.ok(panel.includes(value));
  assert.doesNotMatch(panel,/(?:available_quantity|remaining_quantity)\s*[+*/-]/);
  assert.doesNotMatch(panel,/Math\.random\(|fakeStock|mockRevenue|chartData/);
});
test('UI05 product and variant selection uses catalog API permissions with exact ID fallback',async()=>{
  const picker=await source('src/components/manager/inventory-variant-picker.tsx');
  const panel=await source('src/components/manager/inventory-panel.tsx');
  assert.match(picker,/CATALOG_PERMISSIONS\.read/);
  assert.match(picker,/createCatalogAdminClient/);
  assert.match(picker,/page_size:20/);
  assert.match(picker,/item\.variants\.map/);
  assert.match(picker,/onSelect\(variant\.id\)/);
  assert.match(panel,/inventoryId\(lookup\)/);
  assert.match(panel,/router\.replace\(`\/manager\/inventory\?variant_id=/);
});
test('UI05 operational dialogs remain permission gated and confirm all stock writes',async()=>{
  const panel=await source('src/components/manager/inventory-panel.tsx');
  for(const marker of ['FocusedDialog','submitStock(\'receipt\'','submitStock(\'adjustment\'','submitStatus(event)','canReceive','canAdjust','window.confirm','review and receive','statusUncertain'])assert.ok(panel.toLowerCase().includes(marker.toLowerCase()),`${marker} missing`);
  assert.match(panel,/disabled=\{stockPending\|\|busy\}/);
  assert.match(panel,/statusUncertain\)return/);
});
test('UI05 continues tab-scoped exact-key retry and fail-closed pending stock handling',async()=>{
  const panel=await source('src/components/manager/inventory-panel.tsx');
  for(const marker of ['readPendingStock','writePendingStock','clearPendingStock','sendAttempt(pending)','discardAttempt','stockPending','pendingReady','result.replayed','sessionStorage'])assert.ok(panel.includes(marker));
  assert.ok(panel.indexOf('writePendingStock(stockStore(),attempt)')<panel.indexOf('await sendAttempt(attempt)'));
  assert.match(panel,/The request may have committed/);
  assert.match(panel,/Check current server status/);
  assert.doesNotMatch(panel,/\blocalStorage\b|dangerouslySetInnerHTML|\bfetch\(/);
  assert.equal(INVENTORY_PERMISSIONS.receive,'inventory.batches.manage');
});
test('UI05 saved stock attempt keeps the same canonical payload and idempotency key',()=>{
  const attempt=newStockAttempt('receipt',15,8,{quantity:'2.500',batch_code:'BATCH05',expiry_date:'',supplier_reference:'Supplier',status:'available'},'stock-00000000-0000-4000-8000-000000000000');
  const entries=new Map();const store={getItem:key=>entries.get(key)??null,setItem:(key,value)=>entries.set(key,value),removeItem:key=>entries.delete(key)};
  writePendingStock(store,attempt);
  const restored=readPendingStock(store,15);
  assert.deepEqual(restored,validatedStockAttempt(attempt));
  assert.equal(restored.key,attempt.key);
  assert.equal(restored.payload.quantity,'2.500');
});
test('UI05 responsive styles are imported after UI04 and use reduced motion and focus-visible',async()=>{
  const css=readStyleSection('ui-inventory.css');
  assertStyleOrder('ui-products.css','ui-inventory.css');
  for(const marker of ['.ss-inventory','ss-inv-tabs','ss-inv-metrics','ss-inv-overview-panels','ss-inv-search-results','@media(max-width:580px)','focus-visible','prefers-reduced-motion'])assert.ok(css.includes(marker));
});
test('UI05 stock ID controls and reason fields retain validation constraints',async()=>{
  const panel=await source('src/components/manager/inventory-panel.tsx');
  assert.match(panel,/pattern="\[1-9\]\[0-9\]\*"/);
  assert.match(panel,/minLength=\{3\} maxLength=\{500\}/);
  assert.match(panel,/ADJUSTMENT_TYPES\.map/);
  assert.match(panel,/BATCH_STATUSES\.map/);
  assert.match(panel,/ALERT_TYPES\.map/);
  assert.match(panel,/MOVEMENT_TYPES\.map/);
});
