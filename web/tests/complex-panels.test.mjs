import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const source=name=>readFileSync(new URL(`../src/components/${name}.tsx`,import.meta.url),'utf8');

test('checkout shares confirmed receipt presentation and completion, keeping persistence before first write and same-key retry',()=>{
  const s=source('customer/checkout-panel');
  assert.match(s,/function CheckoutReceipt\(\{receipt\}/);
  assert.match(s,/<CheckoutReceipt receipt=\{receipt\}\/>/);
  assert.equal((s.match(/runAction\(async/g)||[]).length,3);
  assert.match(s,/if\(busy\.current\|\|!ownsResponse\(\)\)return/);
  assert.match(s,/finally\{busy\.current=false;if\(ownsResponse\(\)\)setPending\(false\);\}/);
  assert.equal((s.match(/completeOrder\(result,(?:next|attempt),/g)||[]).length,2);
  assert.equal((s.match(/clearCompletedAttempt\(store,submitted\)/g)||[]).length,1);
  assert.ok(s.indexOf('writePendingAttempt(store,next)')<s.indexOf('await client.checkout(next.addressId,next.note,next.key)'));
  assert.match(s,/client\.checkout\(attempt\.addressId,attempt\.note,attempt\.key\)/);
});
test('address coverage checks use the same single-flight lifecycle without clearing saved coverage or reloading the book',()=>{
  const s=source('customer/addresses-panel');
  assert.match(s,/if\(busy\.current\)return false/);
  assert.match(s,/useState<\{id:number\|null\}\|null>\(null\)/);
  assert.doesNotMatch(s,/setEditId|setEditorOpen/);
  assert.match(s,/if\(mounted\.current&&success\)\{setNotice\(success\);setCoverage\(\{\}\);await load\(false,true\);\}/);
  assert.match(s,/checkSaved=\(address:Address\)=>run\(`/);
  assert.match(s,/checkDraft=\(\)=>run\('draft-coverage'/);
  assert.match(s,/\},undefined,true\);/);
});
test('assistant shares response identity checks and preserves uncertain mutation recovery',()=>{
  const s=source('customer/assistant-panel');
  assert.match(s,/mounted\.current&&currentOwner\.current===owner&&session\.snapshot\(\)\.user\?\.id===owner/);
  assert.match(s,/ownsResponse\(owner\)&&epoch===readEpoch\.current&&currentSelection\.current===selection/);
  assert.equal((s.match(/!isCurrentRead\(epoch,ownerId,selectedId\)/g)||[]).length,2);
  for(const kind of ['send','delete'])assert.ok(s.includes(`reportMutationFailure(error,'${kind}',actionOwner,actionSelected)`));
  assert.match(s,/if\(isUncertainAssistantMutation\(error\)\)setUncertain\(\{kind,selectedId:selection,reviewed:false\}\)/);
});
test('inventory shares four read-only report views and three dialog footers without bypassing write guards',()=>{
  const s=source('manager/inventory-panel');
  assert.equal((s.match(/<InventoryReport /g)||[]).length,4);
  assert.equal((s.match(/<StockDialogActions /g)||[]).length,3);
  assert.match(s,/if\(loading\|\|error\)return <ReportState/);
  assert.match(s,/if\(!report\)return null/);
  assert.match(s,/blocked=\{stockPending\|\|busy\|\|statusUncertain\}/);
  assert.match(s,/if\(writeLock\.current\)return;\s*writeLock\.current=true/);
  assert.equal((s.match(/await runAction\(async\(\)=>/g)||[]).length,3);
  assert.match(s,/finally\{writeLock\.current=false;setBusy\(false\);\}/);
  assert.match(s,/value=\{statusBatch\} disabled=\{stockPending\|\|busy\|\|statusUncertain\}/);
});
test('delivery mutations synchronously lock both paths and retain dual-list reconciliation',()=>{
  const s=source('manager/manager-delivery-panel');
  assert.match(s,/if\(writeLock\.current\)return false;\s*writeLock\.current=true/);
  assert.equal((s.match(/if\(!beginWrite\(\)\)return/g)||[]).length,2);
  assert.equal((s.match(/finally\{endWrite\(\);\}/g)||[]).length,2);
  assert.match(s,/rechecking&&queue&&!queueLoading&&zones&&!zonesLoading/);
});
test('manager order confirmation always opens with cash confirmation and drafts reset',()=>{
  const s=source('manager/manager-order-detail');
  const open=s.slice(s.indexOf('const openAction='),s.indexOf('async function submitAction'));
  assert.match(open,/setNote\(''\);setCash\(false\);setCancelReason\(''\);[\s\S]*setAction\(choice\)/);
  assert.match(s,/target==='delivered'&&!cash/);
});

test('cart reuses shared modal focus lifecycle while preserving compact alert dialog and initiating button',()=>{
  const cart=source('customer/cart-panel'),dialog=source('shared/focused-dialog');
  assert.match(cart,/useDialogFocus\(dialogRef,closeConfirmation,false,Boolean\(confirmAction\),cancelConfirmRef,confirmTriggerRef\)/);
  assert.equal((cart.match(/confirmTriggerRef\.current=event\.currentTarget/g)||[]).length,2);
  assert.doesNotMatch(cart,/ref=\{confirmTriggerRef\}|addEventListener\('keydown'/);
  assert.match(cart,/role="alertdialog" tabIndex=\{-1\}/);
  assert.match(dialog,/useDialogFocus\(dialogRef,onClose,busy\)/);
  assert.match(dialog,/if\(!open\)return/);
  assert.match(dialog,/returnFocus\?\.current\?\?/);
  assert.match(dialog,/initialFocus\?\.current\?\?/);
});
test('inventory search distinguishes unsearched and empty results without a separate searched flag',()=>{
  const s=source('manager/inventory-variant-picker');
  assert.match(s,/useState<AdminProduct\[\]\|null>\(null\)/);
  assert.match(s,/items\?\.length===0/);
  assert.match(s,/items&&items\.length>0/);
  assert.match(s,/onSelect\(variant\.id\);setItems\(null\)/);
  assert.doesNotMatch(s,/setSearched|\[searched,/);
});
test('auth screens directly use the shared frame and cart feedback uses a single mutually exclusive state',()=>{
  for(const [name,stage] of [['login','login'],['register','register'],['verification','verify']]){
    const s=source(`customer/${name}-form`);
    assert.ok(s.includes(`<AuthFrame audience="customer" stage="${stage}"`));
    assert.doesNotMatch(s,/AuthCard|auth-card/);
  }
  const s=source('catalog/add-to-cart');
  assert.match(s,/setFeedback\(null\)/);
  assert.match(s,/setFeedback\(\{tone:'success'/);
  assert.match(s,/setFeedback\(\{tone:'danger'/);
  assert.match(s,/role=\{feedback\.tone==='success'\?'status':'alert'\}/);
  assert.doesNotMatch(s,/setMessage|setError/);
});
