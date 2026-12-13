import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { stylesheetNames, readStyle } from './styles.mjs';

const styles = new URL('../src/styles/', import.meta.url);
const read = name => readFileSync(new URL(name, styles), 'utf8');
const expectedStyles = [
  'base.css',
  'tokens.css',
  'auth.css',
  'manager-workspace.css',
  'customer.css',
  'account.css',
];
test('imported stylesheets exist and are loaded once', () => {
  assert.equal(new Set(stylesheetNames).size, stylesheetNames.length);
  for (const name of stylesheetNames) assert.ok(readStyle(name).trim().length, name);
});

test('shared palette definitions are unique and all new token references resolve', () => {
  const defs = [...read('tokens.css').matchAll(/(--ss-ds-[\w-]+):\s*(#[\da-f]{6});/gi)];
  const palette = new Map(defs.map(m => [m[1], m[2]]));
  assert.equal(defs.length, palette.size);
  assert.equal(palette.size, 16);
  const used = new Set();
  for (const name of expectedStyles.filter(n => n !== 'tokens.css')) {
    const css = read(name);
    assert.doesNotMatch(css, /--ss-ds-[\w-]+\s*:/);
    for (const m of css.matchAll(/var\((--ss-ds-[\w-]+)\)/g)) {
      assert.ok(palette.has(m[1]), `${name}: undefined ${m[1]}`);
      used.add(m[1]);
    }
  }
  assert.deepEqual([...used].sort(), [...palette.keys()].sort());
  assert.equal(palette.get('--ss-ds-text-muted'), '#475569');
  assert.equal(palette.get('--ss-ds-customer-action'), '#2459c5');
  assert.equal(palette.get('--ss-ds-manager-action'), '#245fe2');
});

test('external font import remains first and no additional CSS imports are introduced', () => {
  const css = read('base.css')
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .trimStart();
  assert.match(css, /^@import url\('https:\/\/fonts\.googleapis\.com\//);
  for (const name of expectedStyles.filter(n => n !== 'base.css')) {
    assert.doesNotMatch(read(name), /@import\b/);
  }
});
