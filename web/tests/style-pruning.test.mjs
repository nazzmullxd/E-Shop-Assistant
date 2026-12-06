import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync,readdirSync} from 'node:fs';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
const root=fileURLToPath(new URL('../src/',import.meta.url));
const audit=JSON.parse(readFileSync(new URL('./fixtures/stylesheet-regression.json',import.meta.url),'utf8'));
function sourceFiles(dir){return readdirSync(dir,{withFileTypes:true}).flatMap(entry=>entry.isDirectory()?sourceFiles(join(dir,entry.name)):/\.(ts|tsx|js|mjs|html)$/.test(entry.name)?[join(dir,entry.name)]:[]);}
const corpus=sourceFiles(root).map(file=>readFileSync(file,'utf8')).join('\n');
test('R05 removed rule witnesses are not emitted or referenced by active application source',()=>{
  const classes=new Set(Object.values(audit.sections).flatMap(s=>s.removed_classes));
  assert.ok(classes.size>100);
  for(const name of classes){assert.match(name,/^[a-zA-Z_][\w-]*$/);assert.doesNotMatch(corpus,new RegExp(`(?<![\\w-])${name}(?![\\w-])`),name);}
  assert.equal(Object.values(audit.sections).reduce((sum,s)=>sum+s.removed_rules,0),audit.rules_removed);
});
test('R05 retired preview and unused checkout export stay absent; sensitive button variants reuse the shared primitive',()=>{
  assert.doesNotMatch(corpus,/\bMigrationPage\b|\bsafeId\b/);
  const product=readFileSync(join(root,'components/manager/product-details.tsx'),'utf8');
  const order=readFileSync(join(root,'components/manager/manager-order-detail.tsx'),'utf8');
  assert.match(product,/<TableButton type="button" variant=\{product\.is_active\?'danger':'primary'\}/);
  assert.match(order,/<TableButton type="submit" variant=\{action==='cancel'\?'danger':'primary'\}/);
});
