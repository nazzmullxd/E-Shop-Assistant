import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,readFile,rm,cp} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {execFileSync} from 'node:child_process';
import {createCatalogClient} from '../src/lib/catalog/catalog-client.ts';
import {serviceUnavailable} from '../src/lib/service-unavailable.ts';
import {GET as verificationRedirect} from '../src/app/verify-email/index.html/route.ts';

test('verification redirect keeps query and privacy headers on a same-origin relative target',()=>{
  const response=verificationRedirect(new Request('https://shop.example.com/verify-email/index.html?token=read-only&next=https://outside.example'));
  assert.equal(response.status,302);
  assert.equal(response.headers.get('location'),'/verify-email?token=read-only&next=https://outside.example');
  assert.equal(response.headers.get('referrer-policy'),'no-referrer');
  assert.equal(response.headers.get('cache-control'),'private, no-store');
  assert.equal(response.headers.get('x-content-type-options'),'nosniff');
});

test('backend-free preview returns unavailable instead of empty or synthetic catalog data',async()=>{
  const client=createCatalogClient(()=>{throw new Error('Preview must not issue network requests');},null);
  for(const request of [()=>client.categories(),()=>client.products(),()=>client.product('rice')]) {
    await assert.rejects(request(),error=>error.status===503&&/unavailable/.test(error.message));
  }
  const response=serviceUnavailable();
  assert.equal(response.status,503);
  assert.equal(response.headers.get('cache-control'),'private, no-store');
  assert.equal((await response.json()).error.code,'SERVICE_UNAVAILABLE');
});

test('compatibility assets prepare from a fresh checkout independent of working directory',async()=>{
  const root=await mkdtemp(join(tmpdir(),'smartstock-assets-'));
  try {
    await cp(new URL('../scripts/',import.meta.url),join(root,'scripts'),{recursive:true});
    await cp(new URL('../compatibility/',import.meta.url),join(root,'compatibility'),{recursive:true});
    execFileSync(process.execPath,[join(root,'scripts/prepare-public.mjs')],{cwd:tmpdir()});
    assert.equal(await readFile(join(root,'public/_compat/bridge.html'),'utf8'),
      await readFile(new URL('../compatibility/legacy-link-bridge.html',import.meta.url),'utf8'));
    assert.equal(await readFile(join(root,'public/legacy-route-bridge.mjs'),'utf8'),
      await readFile(new URL('../compatibility/legacy-route-bridge.mjs',import.meta.url),'utf8'));
  } finally {await rm(root,{recursive:true,force:true});}
});
