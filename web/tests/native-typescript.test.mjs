import test from 'node:test';
import assert from 'node:assert/strict';
import {existsSync,readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {checkedAttempt} from '../src/lib/checkout/checkout-client.ts';
import {validatePurchaseIntent} from '../src/lib/auth/purchase-intent.ts';
import {accessFailure} from '../src/lib/shared/resource-state.ts';
import {isUncertainAssistantMutation} from '../src/lib/assistant/assistant-client.ts';
const migrated=['assistant/assistant-client','auth/purchase-intent','auth/safe-return','cart/cart-client','checkout/checkout-client','manager/order-delivery-client','manager/workspace-access','manager/payment-presentation','orders/order-presentation','route-query','shared/resource-state'];
test('S05 migrated modules have a single native source and no type-check suppression',()=>{
 for(const modulePath of migrated){
  const base=fileURLToPath(new URL(`../src/lib/${modulePath}`,import.meta.url));
  assert.ok(existsSync(base+'.ts'),modulePath);assert.ok(!existsSync(base+'.mjs'),modulePath);assert.ok(!existsSync(base+'.d.mts'),modulePath);
  assert.doesNotMatch(readFileSync(base+'.ts','utf8'),/@ts-(?:nocheck|ignore|expect-error)/);
 }
});
test('S05 persisted input guards reject coerced identifiers and non-string attempt keys',()=>{
 const valid={userId:1,addressId:2,note:'',key:'checkout-123',signature:'signature',startedAt:1};
 assert.deepEqual(checkedAttempt(valid),valid);
 assert.throws(()=>checkedAttempt({...valid,key:['checkout-123']}));
 assert.throws(()=>checkedAttempt({...valid,userId:'1'}));
 const intent={path:'/products/rice',variantId:1,quantity:1,createdAt:1000};
 assert.deepEqual(validatePurchaseIntent(intent,1000),intent);
 assert.equal(validatePurchaseIntent({...intent,variantId:'1'},1000),null);
});
test('S05 unknown error inputs preserve strict numeric HTTP classification',()=>{
 assert.equal(accessFailure({status:403}),true);assert.equal(accessFailure({status:'403'}),false);assert.equal(accessFailure(null),false);
 assert.equal(isUncertainAssistantMutation({status:422}),false);assert.equal(isUncertainAssistantMutation({status:'422'}),true);
});

const remainingBatch=['auth/customer-session','catalog/catalog-client','manager/catalog-admin-client','manager/inventory-client','manager/manager-session','orders/orders-client'];
test('S05B all consolidated application modules use one native source',()=>{
 for(const modulePath of [...migrated,...remainingBatch]){
  const base=fileURLToPath(new URL(`../src/lib/${modulePath}`,import.meta.url));
  assert.ok(existsSync(base+'.ts'),modulePath);assert.ok(!existsSync(base+'.mjs'),modulePath);assert.ok(!existsSync(base+'.d.mts'),modulePath);
  assert.doesNotMatch(readFileSync(base+'.ts','utf8'),/@ts-(?:nocheck|ignore|expect-error)/);
 }
});
test('S05B strict check includes every consolidated application modulePath',()=>{
 const cfg=JSON.parse(readFileSync(new URL('../tsconfig.contracts.json',import.meta.url),'utf8'));
 assert.equal(cfg.compilerOptions.strict,true);
 for(const modulePath of [...migrated,...remainingBatch])assert.ok(cfg.files.includes(`src/lib/${modulePath}.ts`),modulePath);
 assert.ok(existsSync(new URL('../config/api-origin.ts',import.meta.url)));
 assert.ok(!existsSync(new URL('../config/api-origin.mjs',import.meta.url)));
 assert.ok(!existsSync(new URL('../config/api-origin.d.mts',import.meta.url)));
});

// R24: retired paths must not become a second implementation again.
test('R24 eight consolidated native modules have no duplicate source',()=>{
 const retired=['assistant/assistant-workspace','cart/quantity-presentation','checkout/attempt-core','checkout/quote-presentation','manager/manager-ui-core','manager/manager-dashboard-core','manager/delivery-ui-core','manager/catalog-media-core'];
 const cfg=JSON.parse(readFileSync(new URL('../tsconfig.contracts.json',import.meta.url),'utf8'));
 for(const name of retired){assert.ok(!existsSync(new URL(`../src/lib/${name}.ts`,import.meta.url)),name);assert.ok(!cfg.files.includes(`src/lib/${name}.ts`),name);}
 assert.equal(new Set(cfg.files).size,cfg.files.length);
});
