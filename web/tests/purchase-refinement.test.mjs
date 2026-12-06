import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {savePurchaseIntent,readPurchaseIntent,takePurchaseIntent,validatePurchaseIntent,authJourneyHref} from '../src/lib/auth/purchase-intent.ts';
const read=p=>readFile(new URL(`../src/${p}`,import.meta.url),'utf8');
const store=()=>{const values=new Map();return {getItem:k=>values.get(k)??null,setItem:(k,v)=>values.set(k,v),removeItem:k=>values.delete(k),values};};
const now=1700000000000;
test('UI14 purchase intent is single-use, product-scoped and never executes a mutation',()=>{
  const s=store();assert.equal(savePurchaseIntent(s,'/products/rice',8,1.25,now),true);
  assert.deepEqual(readPurchaseIntent(s,now),{path:'/products/rice',variantId:8,quantity:1.25,createdAt:now});
  assert.equal(takePurchaseIntent(s,'/products/oil',now),null);assert.ok(readPurchaseIntent(s,now));
  assert.equal(takePurchaseIntent(s,'/products/rice',now).quantity,1.25);assert.equal(readPurchaseIntent(s,now),null);
});
test('UI14 purchase intent rejects invalid destinations, quantities, IDs, expired and future records',()=>{
  const valid={path:'/products/rice',variantId:8,quantity:1,createdAt:now};
  for(const overrides of [{path:'//evil.test'},{path:'/checkout'},{path:'/products/rice?x=1'},{variantId:0},{quantity:0},{quantity:1.0001},{quantity:Infinity},{createdAt:now+1},{createdAt:now-1800001}])assert.equal(validatePurchaseIntent({...valid,...overrides},now),null);
  const s=store();savePurchaseIntent(s,valid.path,8,1,now);assert.equal(readPurchaseIntent(s,now+1800001),null);assert.equal(s.values.size,0);
});
test('UI14 failed storage access does not prevent authentication and malformed data is ignored',()=>{
  const blocked={getItem(){throw Error('denied')},setItem(){throw Error('denied')},removeItem(){throw Error('denied')}};
  assert.equal(savePurchaseIntent(blocked,'/products/rice',8,1,now),false);assert.equal(readPurchaseIntent(blocked,now),null);
  const s=store();savePurchaseIntent(s,'/products/rice',8,1,now);s.values.set([...s.values.keys()][0],'{broken');assert.equal(readPurchaseIntent(s,now),null);
});
test('UI14 authentication links only propagate safe customer routes',()=>{
  assert.equal(authJourneyHref('/register','/products/rice'),'/register?next=%2Fproducts%2Frice');
  assert.equal(authJourneyHref('/verify-email','https://evil.test'),'/verify-email');
  assert.equal(authJourneyHref('/login','/manager'),'/login');
  assert.throws(()=>authJourneyHref('/manager','/products/rice'));
});
test('UI14 restored selection requires authenticated customer confirmation and current product metadata',async()=>{
  const detail=await read('components/catalog/product-detail-interactive.tsx');
  assert.match(detail,/status!=='authenticated'/);assert.match(detail,/takePurchaseIntent/);assert.match(detail,/product\.variants\.find\(item=>item\.id===intent\.variantId\)/);
  assert.match(detail,/setQuantity\(String\(intent\.quantity\)\)/);assert.match(detail,/Review the current price and availability/);assert.doesNotMatch(detail,/cartClient\.setQuantity|\.checkout\(/);
});
test('UI14 inline address editor reuses fields and preserves quote and order guards',async()=>{
  const panel=await read('components/customer/checkout-panel.tsx'),editor=await read('components/customer/checkout-address-editor.tsx'),book=await read('components/customer/addresses-panel.tsx');
  assert.match(panel,/!addressEditor&&storageAvailable/);assert.match(panel,/beginQuote\(previous,addressId,force\)/);assert.match(panel,/void loadQuotes\(saved\.id,true\)/);
  assert.match(panel,/<\/form>:null\}\s*\{addressEditor\?<CheckoutAddressEditor/);assert.match(editor,/client\.updateAddress\(address\.id,payload\):await client\.createAddress\(payload\)/);
  assert.match(editor,/<AddressEditorFields/);assert.match(book,/<AddressEditorFields/);assert.match(book,/initializedEdit\.current!==address\.id/);
  assert.match(panel,/writePendingAttempt\(store,next\)/);assert.match(panel,/client\.checkout\(next\.addressId,next\.note,next\.key\)/);
});
test('UI14 shared form and overlay contracts cover errors, unique IDs and inert background',async()=>{
  const fields=await read('components/shared/forms.tsx'),dialog=await read('components/shared/focused-dialog.tsx'),nav=await read('components/customer/customer-header.tsx');
  assert.equal((fields.match(/\.\.\.fieldAria\(/g)||[]).length,3);assert.equal((fields.match(/<FieldFrame/g)||[]).length,3);assert.match(fields,/'aria-invalid':!!error/);assert.match(fields,/\$\{id\}-error/);
  assert.match(dialog,/const id=useId\(\)/);assert.match(dialog,/sibling\.inert=true/);assert.match(dialog,/element\.inert=false/);assert.match(dialog,/contains\(document\.activeElement\)/);assert.match(nav,/inert=\{!menuOpen\}/);
});
