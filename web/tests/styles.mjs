import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
const root = new URL('../src/', import.meta.url);
const layout = readFileSync(new URL('app/layout.tsx', root), 'utf8');
export const stylesheetNames = [...layout.matchAll(/^import '\.\.\/styles\/([^']+\.css)';$/gm)].map(
  match => match[1]
);
export function readStyle(name) {
  assert.ok(stylesheetNames.includes(name), `Stylesheet is not imported: ${name}`);
  return readFileSync(new URL(`styles/${name}`, root), 'utf8');
}
export function assertStyleOrder(before, after) {
  assert.ok(
    stylesheetNames.includes(before) &&
      stylesheetNames.includes(after) &&
      stylesheetNames.indexOf(before) <= stylesheetNames.indexOf(after)
  );
}
