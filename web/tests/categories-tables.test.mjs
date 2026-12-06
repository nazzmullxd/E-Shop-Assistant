import { readStyleSection, assertStyleOrder } from './style-sections.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {catalogAdminQuery,categoryPayload,createCatalogAdminClient,CATALOG_PERMISSIONS} from '../src/lib/manager/catalog-admin-client.ts';
const read=async name=>readFile(new URL(`../${name}`,import.meta.url),'utf8');
const page='src/components/manager/category-admin.tsx';
const picker='src/components/manager/category-picker.tsx';

const blank={name:'Office supplies',slug:'office-supplies',parent_id:'',description:'',image_url:'',sort_order:'10',is_featured:false,is_active:true};
test('UI03 category list query remains server-driven with bounded parent ID and recognized sort',()=>{
  const query=new URLSearchParams(catalogAdminQuery('categories',{page:3,page_size:20,q:'paper',parent_id:'42',status:'inactive',sort_by:'name'}));
  assert.equal(query.get('page'),'3');assert.equal(query.get('parent_id'),'42');assert.equal(query.get('sort_by'),'name');
  assert.equal(query.get('is_active'),'false');assert.equal(query.get('q'),'paper');
  assert.throws(()=>catalogAdminQuery('categories',{parent_id:'Office supplies'}),/positive ID/);
  assert.throws(()=>catalogAdminQuery('categories',{sort_by:'local_popularity'}),/sort order/);
});
test('UI03 category edit preserves immutable slug; parent values remain validated backend identifiers',()=>{
  const edit=categoryPayload({...blank,parent_id:'42'},{editing:true});
  assert.equal(edit.parent_id,42);assert.equal(edit.is_active,true);assert.equal('slug' in edit,false);
  assert.equal(categoryPayload(blank).slug,'office-supplies');
  assert.throws(()=>categoryPayload({...blank,parent_id:'invalid'}),/positive ID/);
  assert.throws(()=>categoryPayload({...blank,sort_order:'3.5'}),/whole number/);
});
test('UI03 layout uses reusable simple table rather than permanent side-by-side form',async()=>{
  const s=await read(page);
  for(const token of ['DataTable','TableFilterBar','TablePager','StatusBadge','FocusedDialog','CategoryPicker','ss-category-directory'])assert.ok(s.includes(token),token);
  assert.ok(s.includes("editor==='create'"));assert.ok(s.includes("typeof editor==='number'"));
  assert.doesNotMatch(s,/manager-layout|Parent category ID \(optional\)|manager-table-wrap|<table/);
  assert.match(s,/canManage\(user,permissions,CATALOG_PERMISSIONS\.categoryWrite\)/);
  assert.match(s,/canManage\(user,permissions,CATALOG_PERMISSIONS\.read\)/);
});
test('UI03 categories support server pagination, apply/reset, explicit loading/error/empty states',async()=>{
  const s=await read(page);
  for(const token of ['api.categories({...filters,page})','useTableFilters(defaultFilters)','clearFilters','TableMessage kind="loading"','TableMessage kind="error"','No matching categories','data.pagination.has_next','data.pagination.total_items'])assert.ok(s.includes(token),token);
  const filters=await read('src/lib/shared/use-table-filters.ts');for(const token of ['setPage(1)','setFilters({...draft})','setFilters({...defaults})'])assert.ok(filters.includes(token),token);
  assert.doesNotMatch(s,/\.sort\(|\.filter\(category=>|fabricated|mockCategory|bulk delete|export csv/i);
});
test('UI03 parent names are resolved from current backend category objects and detail lookups',async()=>{
  const s=await read(page),selector=await read(picker);
  assert.match(s,/api\.category\(id\)/);
  assert.match(s,/parentNames\[item\.parent_id\]/);
  assert.match(selector,/\.categories\(\{q:search,page:1,page_size:100,sort_by:'name'\}\)/);
  assert.match(selector,/api.*\.category|\.category\(value\)/);
  assert.match(selector,/hasMore\?'Showing the first 100 matches/);
  assert.match(selector,/excludeId/);
  assert.doesNotMatch(s,/parent_id\?\?'—'/);
});
test('UI03 safe modal saves only through authorized FastAPI mutations and blocks invalid stale editing',async()=>{
  const s=await read(page);
  assert.match(s,/api\.createCategory\(form\)/);
  assert.match(s,/api\.updateCategory\(editor,form\)/);
  assert.match(s,/editLoad!=='idle'\|\|editor===null/);
  assert.match(s,/Retry loading/);
  assert.match(s,/disabled=\{typeof editor==='number'\}/);
  assert.match(s,/setFeedback\(/);
  assert.doesNotMatch(s,/deleteCategory|localStorage|sessionStorage|dangerouslySetInnerHTML|\bfetch\(/);
});
test('UI03 table primitives declare accessible column headers, variants and mobile row labels',async()=>{
  const s=await read('src/components/shared/admin-table.tsx');
  for(const text of ["'simple'|'operational'|'detail'|'compact'",'scope="col"','data-label=','caption className="visually-hidden"','aria-live="polite"','totalItems.toLocaleString()','aria-label={`${label} pagination`}'])assert.ok(s.includes(text),text);
  assert.doesNotMatch(s,/sort\(|onClick.*sort|select all/);
});
test('UI03 dialog returns focus, traps keyboard, locks scroll and prevents closing pending writes',async()=>{
  const s=await read('src/components/shared/focused-dialog.tsx');
  for(const text of ['aria-modal="true"','role="dialog"','event.key===\'Escape\'','event.key!==\'Tab\'','document.body.style.overflow','if(previous?.isConnected)previous.focus()','busyRef.current','onCloseRef.current','getClientRects().length>0'])assert.ok(s.includes(text),text);
});
test('UI03 scoped CSS supports category mobile cards, focus visibility and desktop table headers',async()=>{
  const css=readStyleSection('ui-tables.css');
  assertStyleOrder('ui-manager.css','ui-tables.css');
  for(const text of ['.ss-category-admin','.ss-data-table','position:sticky','.ss-table-status-success','.ss-table-filterbar','.ss-category-picker','.ss-dialog-backdrop','@media(max-width:700px)','td::before','data-mobile-hidden','prefers-reduced-motion'])assert.ok(css.includes(text),text);
  assert.doesNotMatch(css,/@import|url\(https?:\/\//i);
});
test('UI03 current API read permissions are still mandatory to fetch category options',async()=>{
  let calls=0;
  const api=createCatalogAdminClient({request:async()=>{calls++;return {data:[],pagination:{page:1,page_size:20,total_items:0,total_pages:0,has_previous:false,has_next:false}};}},()=>[]);
  await assert.rejects(api.categories({q:'food'}),/permission/);
  assert.equal(calls,0);
  const allowed=createCatalogAdminClient({request:async()=>{calls++;return {data:[],pagination:{page:1,page_size:20,total_items:0,total_pages:0,has_previous:false,has_next:false}};}},()=>[CATALOG_PERMISSIONS.read]);
  assert.equal((await allowed.categories({q:'food'})).data.length,0);
  assert.equal(calls,1);
});

test('R29 category editor blocks saving during failed or pending reads and excludes the edited parent',async()=>{
  const s=await read(page);
  assert.match(s,/useState<'create'\|number\|null>\(null\)/);
  assert.match(s,/useState<'idle'\|'loading'\|'failed'>\('idle'\)/);
  assert.match(s,/if\(saving\|\|!canWrite\|\|editLoad!=='idle'\|\|editor===null\)return/);
  assert.match(s,/setEditLoad\('loading'\);setEditAttempt\(n=>n\+1\)/);
  assert.match(s,/if\(active\)\{setActionError\(catalogErrorMessage\(error\)\);setEditLoad\('failed'\)/);
  assert.match(s,/excludeId=\{typeof editor==='number'\?editor:null\}/);
});
