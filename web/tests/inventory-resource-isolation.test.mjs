import { includesCode, indexOfCode } from './code.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  resourceScope,
  beginResource,
  finishResource,
  failResource,
  visibleResource,
} from '../src/lib/resource-state.ts';
const panel = readFileSync(
  new URL('../src/features/inventory/inventory-panel.tsx', import.meta.url),
  'utf8'
);
test('inventory reports use independent loaders and filter dependencies', () => {
  for (const [name, deps] of Object.entries({
    availability: 'api,variant',
    batches: 'api,variant,batchPage,batchFilter,expiringBefore',
    alerts: 'api,variant,alertPage,alertsKind,daysAhead',
    movements: 'api,variant,movementPage,movementKind',
    reconciliation: 'api,variant,reconPage',
  })) {
    const start = indexOfCode(panel, `const ${name}=useResource<`);
    const next = panel.indexOf('const ', start + 6);
    const line = panel.slice(start, next === -1 ? undefined : next);
    assert.ok(line, name);
    assert.ok(includesCode(line, `[${deps}]`), name);
    assert.ok(
      includesCode(
        panel,
        name === 'availability'
          ? `onRetry={${name}.refresh}`
          : `<InventoryReport resource={${name}}`
      ),
      name
    );
  }
  assert.doesNotMatch(panel, /Promise\.all\(tasks\)|setLoadErrors|setLastChecked/);
  assert.match(panel, /reports\.forEach\(report\s*=>\s*report\.refresh\(\)\)/);
  assert.match(panel, /resourceScope\(user\?\.id,\s*rights\)/);
  assert.match(panel, /retain:\s*false/);
  assert.equal((panel.match(/enabled:\s*enabled\s*&&\s*canLedger/g) || []).length, 2);
});
test('one report failure leaves unrelated results intact and cross-scope data stays hidden', () => {
  const scope = resourceScope(7, 'inventory.read', 42);
  const stock = finishResource(beginResource(null, scope, 0, false), { quantity: '4.000' });
  const oldAlerts = resourceScope(scope, 'low_stock', 1);
  const alerts = finishResource(beginResource(null, oldAlerts, 0, false), [{ id: 1 }]);
  const newAlerts = resourceScope(scope, 'expiring', 1);
  assert.deepEqual(visibleResource(alerts, newAlerts, 0, true, false), {
    data: null,
    error: '',
    loading: true,
  });
  const failed = failResource(beginResource(alerts, newAlerts, 0, false), 'offline', false);
  assert.equal(visibleResource(failed, newAlerts, 0, true, false).error, 'offline');
  assert.deepEqual(visibleResource(stock, scope, 0, true, false), {
    data: { quantity: '4.000' },
    error: '',
    loading: false,
  });
  assert.equal(
    visibleResource(stock, resourceScope(8, 'inventory.read', 42), 0, true, false).data,
    null
  );
  assert.equal(visibleResource(stock, scope, 0, false, false).data, null);
});
