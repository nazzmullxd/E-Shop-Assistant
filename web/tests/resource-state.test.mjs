import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  resourceScope,
  beginResource,
  finishResource,
  failResource,
  visibleResource,
  accessFailure,
} from '../src/lib/resource-state.ts';
const read = path => readFileSync(new URL(`../src/${path}`, import.meta.url), 'utf8');
const scope = resourceScope(1, 'read', { q: 'rice' }, 1);
const other = resourceScope(2, 'read', { q: 'rice' }, 1);
const row = { id: 10 };
const loaded = finishResource(beginResource(null, scope, 0, true), row);
test('scoped resources never expose records, errors or loading from another identity, permission or query', () => {
  for (const changed of [
    other,
    resourceScope(1, 'write', { q: 'rice' }, 1),
    resourceScope(1, 'read', { q: 'rice' }, 2),
    resourceScope(1, 'read', { q: 'tea' }, 1),
  ]) {
    assert.deepEqual(visibleResource(loaded, changed, 0, true, true), {
      data: null,
      error: '',
      loading: true,
    });
    assert.equal(beginResource(loaded, changed, 1, true).data, null);
  }
  assert.deepEqual(visibleResource(loaded, scope, 0, false, true), {
    data: null,
    error: '',
    loading: false,
  });
});
test('refresh retains only same-scope data when requested; clear policy stays clear', () => {
  assert.deepEqual(visibleResource(loaded, scope, 1, true, true), {
    data: row,
    error: '',
    loading: true,
  });
  assert.equal(visibleResource(loaded, scope, 1, true, false).data, null);
  assert.equal(beginResource(loaded, scope, 1, false).data, null);
  assert.equal(beginResource(loaded, scope, 1, true).data, row);
});
test('transient errors preserve stale data, access failures discard it', () => {
  const pending = beginResource(loaded, scope, 1, true);
  assert.deepEqual(visibleResource(failResource(pending, 'offline', false), scope, 1, true, true), {
    data: row,
    error: 'offline',
    loading: false,
  });
  for (const status of [401, 403, 404]) {
    assert.equal(failResource(pending, 'denied', accessFailure({ status })).data, null);
  }
  assert.equal(accessFailure(new Error('offline')), false);
  assert.equal(accessFailure({ status: 500 }), false);
  assert.equal(finishResource(pending, { id: 11 }).error, '');
});
test('table controls share native button variants and retain explicit submit types', () => {
  const button = read('components/table-button.tsx');
  assert.match(button, /type\s*=\s*'button'/);
  assert.match(button, /ss-table-button-\$\{variant\}/);
  assert.match(button, /\{\.\.\.props\}/);
  for (const file of [
    'components/admin-table',
    'components/focused-dialog',
    'features/catalog/product-admin',
    'features/inventory/inventory-panel',
  ]) {
    assert.match(read(`${file}.tsx`), /<TableButton/);
  }
  assert.match(read('features/catalog/product-admin.tsx'), /<TableButton[^>]*type="submit"/);
});
