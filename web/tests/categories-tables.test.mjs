import { includesCode } from './code.mjs';
import { readStyle, assertStyleOrder } from './styles.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import {
  catalogAdminQuery,
  categoryPayload,
  createCatalogAdminClient,
  CATALOG_PERMISSIONS,
} from '../src/features/catalog/catalog-admin-client.ts';
const read = async name => readFile(new URL(`../${name}`, import.meta.url), 'utf8');
const page = 'src/features/catalog/category-admin.tsx';
const picker = 'src/features/catalog/category-picker.tsx';

const blank = {
  name: 'Office supplies',
  slug: 'office-supplies',
  parent_id: '',
  description: '',
  image_url: '',
  sort_order: '10',
  is_featured: false,
  is_active: true,
};
test('category list query remains server-driven with bounded parent ID and recognized sort', () => {
  const query = new URLSearchParams(
    catalogAdminQuery('categories', {
      page: 3,
      page_size: 20,
      q: 'paper',
      parent_id: '42',
      status: 'inactive',
      sort_by: 'name',
    })
  );
  assert.equal(query.get('page'), '3');
  assert.equal(query.get('parent_id'), '42');
  assert.equal(query.get('sort_by'), 'name');
  assert.equal(query.get('is_active'), 'false');
  assert.equal(query.get('q'), 'paper');
  assert.throws(
    () => catalogAdminQuery('categories', { parent_id: 'Office supplies' }),
    /positive ID/
  );
  assert.throws(
    () => catalogAdminQuery('categories', { sort_by: 'local_popularity' }),
    /sort order/
  );
});
test('category edit preserves immutable slug; parent values remain validated backend identifiers', () => {
  const edit = categoryPayload({ ...blank, parent_id: '42' }, { editing: true });
  assert.equal(edit.parent_id, 42);
  assert.equal(edit.is_active, true);
  assert.equal('slug' in edit, false);
  assert.equal(categoryPayload(blank).slug, 'office-supplies');
  assert.throws(() => categoryPayload({ ...blank, parent_id: 'invalid' }), /positive ID/);
  assert.throws(() => categoryPayload({ ...blank, sort_order: '3.5' }), /whole number/);
});
test('layout uses reusable simple table rather than permanent side-by-side form', async () => {
  const s = await read(page);
  for (const token of [
    'DataTable',
    'TableFilterBar',
    'TablePager',
    'StatusBadge',
    'FocusedDialog',
    'CategoryPicker',
    'ss-category-directory',
  ]) {
    assert.ok(includesCode(s, token), token);
  }
  assert.ok(includesCode(s, "editor==='create'"));
  assert.ok(includesCode(s, "typeof editor==='number'"));
  assert.doesNotMatch(
    s,
    /manager-layout|Parent category ID \(optional\)|manager-table-wrap|<table/
  );
  assert.match(s, /canManage\(user,\s*permissions,\s*CATALOG_PERMISSIONS\.categoryWrite\)/);
  assert.match(s, /canManage\(user,\s*permissions,\s*CATALOG_PERMISSIONS\.read\)/);
});
test('categories support server pagination, apply/reset, explicit loading/error/empty states', async () => {
  const s = await read(page);
  for (const token of [
    'api.categories({...filters,page})',
    'useTableFilters(defaultFilters)',
    'clearFilters',
    'TableMessage kind="loading"',
    'TableMessage kind="error"',
    'No matching categories',
    'data.pagination.has_next',
    'data.pagination.total_items',
  ]) {
    assert.ok(includesCode(s, token), token);
  }
  const filters = await read('src/lib/use-table-filters.ts');
  for (const token of ['setPage(1)', 'setFilters({...draft})', 'setFilters({...defaults})']) {
    assert.ok(includesCode(filters, token), token);
  }
  assert.doesNotMatch(
    s,
    /\.sort\(|\.filter\(category=>|fabricated|mockCategory|bulk delete|export csv/i
  );
});
test('parent names are resolved from current backend category objects and detail lookups', async () => {
  const s = await read(page);
  const selector = await read(picker);
  assert.match(s, /api\.category\(id\)/);
  assert.match(s, /parentNames\[item\.parent_id\]/);
  assert.match(
    selector,
    /\.categories\(\{\s*q:\s*search,\s*page:\s*1,\s*page_size:\s*100,\s*sort_by:\s*'name'\s*\}\)/
  );
  assert.match(selector, /api.*\.category|\.category\(value\)/);
  assert.match(selector, /hasMore\s*\?\s*'Showing the first 100 matches/);
  assert.match(selector, /excludeId/);
  assert.doesNotMatch(s, /parent_id\?\?'—'/);
});
test('safe modal saves only through authorized FastAPI mutations and blocks invalid stale editing', async () => {
  const s = await read(page);
  assert.match(s, /api\.createCategory\(form\)/);
  assert.match(s, /api\.updateCategory\(editor,\s*form\)/);
  assert.match(s, /editLoad\s*!==\s*'idle'\s*\|\|\s*editor\s*===\s*null/);
  assert.match(s, /Retry loading/);
  assert.match(s, /disabled=\{typeof editor\s*===\s*'number'\}/);
  assert.match(s, /setFeedback\(/);
  assert.doesNotMatch(
    s,
    /deleteCategory|localStorage|sessionStorage|dangerouslySetInnerHTML|\bfetch\(/
  );
});
test('table primitives declare accessible column headers, variants and mobile row labels', async () => {
  const s = await read('src/components/admin-table.tsx');
  for (const text of [
    "'simple'|'operational'|'detail'|'compact'",
    'scope="col"',
    'data-label=',
    'caption className="visually-hidden"',
    'aria-live="polite"',
    'totalItems.toLocaleString()',
    'aria-label={`${label} pagination`}',
  ]) {
    assert.ok(includesCode(s, text), text);
  }
  assert.doesNotMatch(s, /sort\(|onClick.*sort|select all/);
});
test('dialog returns focus, traps keyboard, locks scroll and prevents closing pending writes', async () => {
  const s = await read('src/components/focused-dialog.tsx');
  for (const text of [
    'aria-modal="true"',
    'role="dialog"',
    "event.key==='Escape'",
    "event.key!=='Tab'",
    'document.body.style.overflow',
    'if(previous?.isConnected)previous.focus()',
    'busyRef.current',
    'onCloseRef.current',
    'getClientRects().length>0',
  ]) {
    assert.ok(includesCode(s, text), text);
  }
});
test('scoped CSS supports category mobile cards, focus visibility and desktop table headers', async () => {
  const css = readStyle('manager-workspace.css');
  assertStyleOrder('manager-workspace.css', 'manager-workspace.css');
  for (const text of [
    '.ss-category-admin',
    '.ss-data-table',
    'position:sticky',
    '.ss-table-status-success',
    '.ss-table-filterbar',
    '.ss-category-picker',
    '.ss-dialog-backdrop',
    '@media(max-width:700px)',
    'td::before',
    'data-mobile-hidden',
    'prefers-reduced-motion',
  ]) {
    assert.ok(includesCode(css, text), text);
  }
  assert.doesNotMatch(css, /@import|url\(https?:\/\//i);
});
test('current API read permissions are still mandatory to fetch category options', async () => {
  let calls = 0;
  const api = createCatalogAdminClient(
    {
      request: async () => {
        calls++;
        return {
          data: [],
          pagination: {
            page: 1,
            page_size: 20,
            total_items: 0,
            total_pages: 0,
            has_previous: false,
            has_next: false,
          },
        };
      },
    },
    () => []
  );
  await assert.rejects(api.categories({ q: 'food' }), /permission/);
  assert.equal(calls, 0);
  const allowed = createCatalogAdminClient(
    {
      request: async () => {
        calls++;
        return {
          data: [],
          pagination: {
            page: 1,
            page_size: 20,
            total_items: 0,
            total_pages: 0,
            has_previous: false,
            has_next: false,
          },
        };
      },
    },
    () => [CATALOG_PERMISSIONS.read]
  );
  assert.equal((await allowed.categories({ q: 'food' })).data.length, 0);
  assert.equal(calls, 1);
});

test('category editor blocks saving during failed or pending reads and excludes the edited parent', async () => {
  const s = await read(page);
  assert.match(s, /useState<'create'\s*\|\s*number\s*\|\s*null>\(null\)/);
  assert.match(s, /useState<'idle'\s*\|\s*'loading'\s*\|\s*'failed'>\('idle'\)/);
  assert.match(
    s,
    /if\s*\(saving\s*\|\|\s*!canWrite\s*\|\|\s*editLoad\s*!==\s*'idle'\s*\|\|\s*editor\s*===\s*null\)\s*return/
  );
  assert.match(s, /setEditLoad\('loading'\);\s*setEditAttempt\(n\s*=>\s*n\s*\+\s*1\)/);
  assert.match(
    s,
    /if\s*\(active\)\s*\{\s*setActionError\(catalogErrorMessage\(error\)\);\s*setEditLoad\('failed'\)/
  );
  assert.match(s, /excludeId=\{typeof editor\s*===\s*'number'\s*\?\s*editor\s*:\s*null\}/);
});
