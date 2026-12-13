import { includesCode } from './code.mjs';
import { readStyle, assertStyleOrder } from './styles.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
const read = filename => readFile(new URL(`../${filename}`, import.meta.url), 'utf8');

test('shared account navigation uses only the three existing customer destinations', async () => {
  const nav = await read('src/features/account/customer-account-nav.tsx');
  for (const token of [
    "{label:'Saved addresses',href:'/addresses'",
    "{label:'My orders',href:'/orders'",
    "{label:'AI assistant',href:'/assistant'",
    'aria-label="Customer account"',
    'aria-current=',
  ]) {
    assert.ok(includesCode(nav, token), token);
  }
  assert.doesNotMatch(nav, /href=['"]\/account/);
});

test('signed-in storefront navigation exposes saved addresses on desktop and mobile without duplicate links', async () => {
  const header = await read('src/features/storefront/customer-header.tsx');
  assert.match(header, /label:\s*'Saved addresses',\s*href:\s*'\/addresses'/);
  assert.match(header, /navLinks\.map/);
  assert.doesNotMatch(
    header,
    /authenticated\?<Link href="\/addresses" onClick=\{closeMenu\}.*Saved addresses/
  );
});

test('address book reads only the authenticated customer address collection and supports deep-linked editing safely', async () => {
  const panel = await read('src/features/account/addresses-panel.tsx');
  for (const token of [
    'client.listAddresses()',
    "const editParam=params.get('edit')",
    'rows.find(item=>item.id===requestedEdit)',
    "Only records returned by the authenticated customer's own list can be opened for editing.",
    'router.replace(`/addresses?edit=${address.id}`,{scroll:false})',
  ]) {
    assert.ok(includesCode(panel, token), token);
  }
  assert.doesNotMatch(panel, /fetch\(|\/customers\/\d+\/addresses|customer_id\s*=/);
});

test('create, edit, default and delete actions use existing checkout client contracts', async () => {
  const panel = await read('src/features/account/addresses-panel.tsx');
  for (const token of [
    'client.createAddress(payload)',
    'client.updateAddress(editId!,payload)',
    'client.makeDefault(action.address.id)',
    'client.deleteAddress(action.address.id)',
    'payloadFrom(draft,creating)',
    'setCoverage({})',
    'await load(false,true)',
  ]) {
    assert.ok(includesCode(panel, token), token);
  }
  assert.doesNotMatch(panel, /window\.confirm|window\.prompt|raw address id|customer_id/);
});

test('default and delete mutations require explicit accessible confirmation', async () => {
  const panel = await read('src/features/account/addresses-panel.tsx');
  for (const token of [
    "setConfirmAction({kind:'default',address})",
    "setConfirmAction({kind:'delete',address})",
    '<ConfirmationDialog',
    "confirmText={confirmAction.kind==='delete'?'Delete address':'Make default'}",
    'onCancel={()=>setConfirmAction(null)}',
    'onConfirm={()=>void confirm()}',
  ]) {
    assert.ok(includesCode(panel, token), token);
  }
  assert.match(panel, /ConfirmationDialog\s+title=/);
});

test('address editor groups fields, marks required values, uses autocomplete and displays server errors inline', async () => {
  const panel = await read('src/features/account/address-editor-fields.tsx');
  for (const token of [
    'Recipient and contact',
    'Delivery location',
    "required={'required'in item&&item.required}",
    'autoComplete={item.autoComplete}',
    'ss-address-form-error',
    'role="alert"',
    'Delivery instructions',
    'maxLength={1000}',
    'Set as my default address',
  ]) {
    assert.ok(includesCode(panel, token), token);
  }
});

test('serviceability remains a backend check and does not block saving an address outside a delivery zone', async () => {
  const panel =
    (await read('src/features/account/addresses-panel.tsx')) +
    (await read('src/features/account/address-editor-fields.tsx'));
  for (const token of [
    'client.checkSaved(address.id)',
    'client.checkDraft({city:draft.city,area:draft.area,postal_code:draft.postal_code})',
    'Coverage is based on city, area and postal code. It does not prevent saving an address.',
    'An address can be saved even when it is outside an active delivery zone.',
  ]) {
    assert.ok(includesCode(panel, token), token);
  }
  assert.doesNotMatch(panel, /if\(!draftCoverage|!coverage\[address\.id\].*return/);
});

test('address cards expose real contact, location, default and serviceability states without fabricated options', async () => {
  const panel =
    (await read('src/features/account/addresses-panel.tsx')) +
    (await read('src/features/account/address-editor-fields.tsx'));
  for (const token of [
    'address.recipient_name',
    'address.phone',
    'addressLines(address)',
    'address.is_default',
    'Coverage not checked',
    'result.serviceable',
    'value.delivery_zone?.name',
    'addresses.length',
  ]) {
    assert.ok(includesCode(panel, token), token);
  }
  assert.doesNotMatch(
    panel,
    /Dhaka North|Dhaka South|sampleAddress|fakeAddress|mockCoverage|Math\.random\(/
  );
});

test('addresses page has an account loading state and keeps the existing customer guard', async () => {
  const page = await read('src/app/(customer)/(protected)/addresses/page.tsx');
  const loading = await read('src/app/(customer)/(protected)/addresses/loading.tsx');
  assert.match(page, /AddressesPanel/);
  for (const token of [
    'Saved addresses',
    'aria-busy="true"',
    'ss-address-skeleton',
    'My orders',
    'AI assistant',
  ]) {
    assert.ok(includesCode(loading, token), token);
  }
});

test('account styles are storefront-scoped, responsive, focus-visible and reduced-motion aware', async () => {
  const css = readStyle('account.css');
  for (const token of [
    '.ss-account-page',
    '.ss-account-nav',
    '.ss-address-card-grid',
    '.ss-address-card',
    '.ss-address-form-grid',
    '.ss-address-coverage',
    '.ss-address-skeleton',
    '@media(max-width:980px)',
    '@media(max-width:760px)',
    '@media(max-width:560px)',
    '@media(max-width:370px)',
    '@media(prefers-reduced-motion:reduce)',
  ]) {
    assert.ok(includesCode(css, token), token);
  }
  assert.doesNotMatch(css, /(^|})\s*(body|html|:root)\s*\{/);
  assert.match(css, /focus-visible/);
  assertStyleOrder('customer.css', 'account.css');
});
