import {readStyleSection} from './style-sections.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile, readdir} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {dirname, join, resolve, sep} from 'node:path';

const here=dirname(fileURLToPath(import.meta.url));
const project=resolve(here,'../..');
const web=resolve(here,'..');
const read=async path=>readFile(path,'utf8');
const digest=bytes=>createHash('sha256').update(bytes).digest('hex');

test('maintained base stylesheet sections match the active regression snapshots',async()=>{
  const fixture=JSON.parse(await read(join(here,'fixtures/stylesheet-regression.json')));
  for(const [name,entry] of Object.entries(fixture.sections)){
    assert.equal(digest(readStyleSection(name)),entry.active_sha256,name);
  }
});

test('all current page files are represented in the route inventory',async()=>{
  const routes=JSON.parse(await read(join(here,'fixtures/routes.json')));
  async function pages(directory){
    const entries=await readdir(directory,{withFileTypes:true});
    const children=await Promise.all(entries.map(entry=>entry.isDirectory()?pages(join(directory,entry.name)):entry.name==='page.tsx'?[join(directory,entry.name)]:[]));
    return children.flat();
  }
  const actual=(await pages(join(web,'src/app'))).map(path=>path.slice(web.length+1).split(sep).join('/')).sort();
  assert.deepEqual(routes.map(row=>row.source).sort(),actual);
  assert.equal(new Set(routes.map(row=>row.next)).size,routes.length);
});

test('App Router and pinned application dependencies are present',async()=>{
  const pkg=JSON.parse(await read(join(web,'package.json')));
  assert.equal(pkg.dependencies.next,'16.4.6');
  assert.equal(pkg.dependencies.react,'19.3.1');
  assert.equal(pkg.dependencies['react-dom'],'19.3.1');
  assert.equal(pkg.scripts.typecheck,'tsc --noEmit');
  assert.equal(pkg.scripts.lint,'eslint .');
  assert.ok((await readdir(join(web,'src/app/(customer)'))).includes('page.tsx'));
  const config=await read(join(web,'next.config.ts'));
  assert.match(config,/apiRewrite\(upstream\)/);
  assert.doesNotMatch(config,/NEXT_PUBLIC_.*ORIGIN/);
});

test('home content uses live server catalog records',async()=>{
  const home=await read(join(web,'src/app/(customer)/page.tsx'));
  for(const term of ['catalog.categories()',"catalog.products({page:1,pageSize:8,sortBy:'featured'})",'ss-home-title','ProductTile','CategoryCard','Promise.allSettled','ss-home-hero'])assert.ok(home.includes(term),term);
  assert.doesNotMatch(home,/hardcoded product|Fake product|mockProducts|Math\.random/i);
});

test('deployment uses the active frontend build',async()=>{
  const compose=await read(join(project,'deploy/local/compose.yaml'));
  assert.match(compose,/Dockerfile.frontend/);
  assert.doesNotMatch(compose,/frontend-legacy|source\.zip/);
});

test('locally served Bootstrap matches its recorded checksum and includes its license',async()=>{
  const css=await readFile(join(web,'public/vendor/bootstrap-5.3.3.min.css'));
  const provenance=await read(join(web,'public/vendor/README.txt'));
  assert.ok(provenance.includes('SHA-256: '+digest(css)));
  assert.match(await read(join(web,'public/vendor/bootstrap-LICENSE.txt')),/MIT License/);
  assert.match(await read(join(web,'src/app/layout.tsx')),/href="\/vendor\/bootstrap-5\.3\.3\.min\.css"/);
});
