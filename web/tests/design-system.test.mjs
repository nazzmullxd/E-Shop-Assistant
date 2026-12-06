import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync, readdirSync} from 'node:fs';
import {stylesheetNames, sectionNames, readStyleSection} from './style-sections.mjs';

const styles = new URL('../src/styles/', import.meta.url);
const read = name => readFileSync(new URL(name, styles), 'utf8');
const expectedStyles = ['base.css','tokens.css','auth.css','manager-workspace.css','customer.css','account.css'];
const expectedSections = ['storefront-theme.css','app.css','manager.css','migration.css','ui-foundation.css','ui-manager.css','ui-tables.css','ui-products.css','ui-inventory.css','ui-orders.css','ui-delivery.css','ui-storefront.css','ui-catalog.css','ui-checkout.css','ui-account.css','ui-assistant.css'];

test('S03 loads six canonical stylesheets and retains every former cascade section in order', () => {
  assert.deepEqual(stylesheetNames, expectedStyles);
  assert.deepEqual(readdirSync(styles).filter(n=>n.endsWith('.css')).sort(), [...expectedStyles].sort());
  assert.deepEqual(sectionNames, expectedSections);
  for (const name of expectedSections) assert.ok(readStyleSection(name).trim().length, name);
});

test('S03 shared palette definitions are unique and all new token references resolve', () => {
  const defs = [...read('tokens.css').matchAll(/(--ss-ds-[\w-]+):\s*(#[\da-f]{6});/gi)];
  const palette = new Map(defs.map(m=>[m[1],m[2]]));
  assert.equal(defs.length, palette.size);
  assert.equal(palette.size,16);
  const used = new Set();
  for (const name of expectedStyles.filter(n=>n!=='tokens.css')) {
    const css=read(name);
    assert.doesNotMatch(css,/--ss-ds-[\w-]+\s*:/);
    for (const m of css.matchAll(/var\((--ss-ds-[\w-]+)\)/g)) {
      assert.ok(palette.has(m[1]),`${name}: undefined ${m[1]}`);
      used.add(m[1]);
    }
  }
  assert.deepEqual([...used].sort(), [...palette.keys()].sort());
  assert.equal(palette.get('--ss-ds-text-muted'),'#475569');
  assert.equal(palette.get('--ss-ds-customer-action'),'#2459c5');
  assert.equal(palette.get('--ss-ds-manager-action'),'#245fe2');
});

test('S03 external font import remains first and no additional CSS imports are introduced', () => {
  const css=read('base.css').replace(/\/\*[\s\S]*?\*\//g,'').trimStart();
  assert.match(css,/^@import url\('https:\/\/fonts\.googleapis\.com\//);
  for (const name of expectedStyles.filter(n=>n!=='base.css')) assert.doesNotMatch(read(name),/@import\b/);
});
