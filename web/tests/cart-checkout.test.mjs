import { readStyleSection, assertStyleOrder } from './style-sections.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const read=filename=>readFile(new URL(`../${filename}`,import.meta.url),'utf8');

test('UI10 cart is a live quote view and keeps the backend as price and stock authority',async()=>{
  const s=await read('src/components/customer/cart-panel.tsx');
  for(const token of ['client.getQuote()','formatPrice(item.unit_price,\'BDT\')','formatPrice(item.line_total,\'BDT\')',
    'formatPrice(quote.subtotal_amount,\'BDT\')','quote.priced_at','quote.can_checkout','quote.blockers.map',
    'Delivery charges and final availability are confirmed during checkout','Current subtotal'])assert.ok(s.includes(token),token);
  assert.doesNotMatch(s,/Math\.random\(|mockCart|fakePrice|sampleStock|localStorage/);
});

test('UI10 cart quantity update preserves exact decimal normalization and server stock checks',async()=>{
  const s=await read('src/components/customer/cart-panel.tsx');
  for(const token of ['normalizeCartQuantity(drafts[item.variant_id]??\'\')','Number(quantity)>Number(item.available_quantity)',
    'client.setQuantity(item.variant_id,quantity)','step={step}','validateQuantityDraft','quantityRule','item.availability!==\'inactive\'&&stock>0',
    'queueCartMutation(()=>','return operation()','await client.getQuote()'])assert.ok(s.includes(token),token);
});

test('UI10 destructive cart actions require an accessible confirmation before mutation',async()=>{
  const s=await read('src/components/customer/cart-panel.tsx');
  for(const token of ['setConfirmAction({kind:\'remove\',item})','setConfirmAction({kind:\'clear\'})',
    'role="alertdialog"','aria-modal="true"','aria-labelledby="ss-cart-confirm-title"',
    'useDialogFocus(dialogRef,closeConfirmation,false,Boolean(confirmAction),cancelConfirmRef,confirmTriggerRef)',
    'performConfirmedAction','client.clear()','client.remove(item.variant_id)'])assert.ok(s.includes(token),token);
  assert.doesNotMatch(s,/window\.confirm|addEventListener\('keydown'/);
  const shared=await read('src/components/shared/focused-dialog.tsx');
  for(const token of ["event.key==='Escape'", "event.key!=='Tab'",'initialFocus?.current','returnFocus?.current','sibling.inert=true','if(previous?.isConnected)previous.focus()'])assert.ok(shared.includes(token),token);
  assert.doesNotMatch(s,/ref=\{confirmTriggerRef\}/);
});

test('UI10 cart checkout remains unavailable for quote blockers, loading or quote failure',async()=>{
  const s=await read('src/components/customer/cart-panel.tsx');
  assert.match(s,/quote\.can_checkout&&!blocked/);
  assert.match(s,/disabled aria-disabled="true">Continue to checkout/);
  assert.match(s,/Could not load a current cart quote/);
  assert.match(s,/quote\.blockers\.length/);
  assert.match(s,/Your cart meets the current merchandise checks/);
});

test('UI10 cart uses responsive line items, live summary and checkout progress without fabricated product media',async()=>{
  const s=await read('src/components/customer/cart-panel.tsx');
  for(const token of ['ss-flow-progress','ss-cart-item-list','ss-cart-availability','ss-cart-quantity',
    'ss-cart-summary','ss-cart-summary-total','ss-cart-empty','ss-checkout-dialog-backdrop'])assert.ok(s.includes(token),token);
  assert.doesNotMatch(s,/<img|product\.image|image_url/);
});

test('UI10 checkout presents saved address selection and backend delivery serviceability',async()=>{
  const s=await read('src/components/customer/checkout-panel.tsx');
  for(const token of ['client.listAddresses()','client.deliveryQuote(addressId)','addresses.map(address',
    'checked={selectedId===address.id}','selectAddress(address.id)','delivery.serviceable',
    'delivery.delivery_zone?.name','Manage addresses','Add a delivery address'])assert.ok(s.includes(token),token);
});

test('UI10 checkout keeps the stepwise single-page flow, note and explicit COD explanation',async()=>{
  const s=await read('src/components/customer/checkout-panel.tsx');
  for(const token of ['ss-flow-progress','ss-checkout-grid','Delivery address','Delivery availability',
    'Delivery instructions','maxLength={1000}','Cash on Delivery','No online payment is collected during checkout',
    'Place Cash on Delivery order'])assert.ok(s.includes(token),token);
  assert.doesNotMatch(s,/sslcommerz|stripe|paypal|payment gateway/i);
});

test('UI10 checkout re-fetches cart and delivery quotes and compares signatures before creating a new attempt',async()=>{
  const s=await read('src/components/customer/checkout-panel.tsx');
  for(const token of ['client.cartQuote(),client.deliveryQuote(selectedId)',
    'checkoutQuoteMatches(cart,delivery,latestCart,latestDelivery,selectedId)',
    'Your cart or delivery quote changed','const next=newAttempt(user.id,selectedId,note,quoteSignature(latestCart,latestDelivery)!',
    'writePendingAttempt(store,next)','await client.checkout(next.addressId,next.note,next.key)'])assert.ok(s.includes(token),token);
});

test('UI10 uncertain checkout preserves same-key retry and recent-order reconciliation without creating another key',async()=>{
  const s=await read('src/components/customer/checkout-panel.tsx');
  for(const token of ['readPendingAttempt(store,user.id)','attemptCorrupt',
    'client.checkout(attempt.addressId,attempt.note,attempt.key)','client.recentOrders()',
    'Review recent orders','Retry original request safely','No new idempotency key will be generated',
    'recent-order match alone does not establish'])assert.ok(s.includes(token),token);
  assert.match(s,/!receipt&&attemptStateLoaded&&!loading&&!attempt&&!attemptCorrupt/);
});

test('UI10 receipt renders backend-persisted receipt values and order tracking link',async()=>{
  const s=await read('src/components/customer/checkout-panel.tsx');
  for(const token of ['receipt.order_number','receipt.status','receipt.payment_status','receipt.created_at',
    'receipt.items.map','receipt.subtotal_amount','receipt.delivery_fee','receipt.total_amount',
    '`/orders/${receipt.order_id}`','persisted checkout snapshot'])assert.ok(s.includes(token),token);
  assert.doesNotMatch(s,/items\.reduce|subtotal_amount\s*\+|delivery_fee\s*\+/);
});

test('UI10 scoped styles cover cart, checkout, receipt, confirmation, focus and narrow responsive layouts',async()=>{
  const css=readStyleSection('ui-checkout.css');
  for(const token of ['.ss-cart-page','.ss-cart-item-list','.ss-cart-summary','.ss-checkout-page',
    '.ss-address-choice-list','.ss-checkout-serviceable','.ss-checkout-summary','.ss-receipt-card',
    '.ss-checkout-uncertain','.ss-checkout-confirm-dialog','@media(max-width:820px)',
    '@media(max-width:600px)','@media(max-width:370px)','@media(prefers-reduced-motion:reduce)'])assert.ok(css.includes(token),token);
  assert.doesNotMatch(css,/(^|})\s*(body|html|:root)\s*\{/);
  assertStyleOrder('ui-catalog.css','ui-checkout.css');
});

test('UI10 checkout waits for tab-scoped attempt restoration before exposing a new-order form',async()=>{
  const s=await read('src/components/customer/checkout-panel.tsx');
  assert.match(s,/const \[recovery,setRecovery\]=useState<CheckoutAttempt\|CorruptCheckoutAttempt\|null\|undefined>\(undefined\)/);
  assert.match(s,/const attemptStateLoaded=recovery!==undefined/);
  assert.match(s,/attemptStateLoaded&&selected&&quoteAligned/);
  assert.match(s,/!receipt&&attemptStateLoaded&&!loading&&!attempt&&!attemptCorrupt/);
  assert.match(s,/!receipt&&\(attempt\|\|attemptCorrupt\)/);
});

test('UI10 checkout distinguishes an empty address book from an address-list API failure',async()=>{
  const s=await read('src/components/customer/checkout-panel.tsx');
  assert.match(s,/const \[addressesLoaded,setAddressesLoaded\]=useState\(false\)/);
  assert.match(s,/setAddresses\(saved\);setAddressesLoaded\(true\)/);
  assert.match(s,/!addressesLoaded\?<section/);
  assert.match(s,/addressesLoaded&&addresses\.length===0/);
  assert.match(s,/Retry address loading/);
});
