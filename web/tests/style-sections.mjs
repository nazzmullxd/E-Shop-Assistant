import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';

const root = new URL('../src/', import.meta.url);
const layout = readFileSync(new URL('app/layout.tsx', root), 'utf8');
export const stylesheetNames = [...layout.matchAll(/^import '\.\.\/styles\/([^']+\.css)';$/gm)].map(match => match[1]);
const sections = new Map();
for (const name of stylesheetNames) {
  const css = readFileSync(new URL(`styles/${name}`, root), 'utf8');
  for (const match of css.matchAll(/\/\* S03 section: ([\w.-]+) \*\/\n([\s\S]*?)\/\* S03 end: \1 \*\//g)) {
    assert.ok(!sections.has(match[1]), `Duplicate style section: ${match[1]}`);
    sections.set(match[1], match[2]);
  }
}
export const sectionNames = [...sections.keys()];
export function readStyleSection(name) {
  assert.ok(sections.has(name), `Missing imported style section: ${name}`);
  return sections.get(name);
}
export function assertStyleOrder(before, after) {
  assert.ok(sections.has(before) && sections.has(after) && sectionNames.indexOf(before) < sectionNames.indexOf(after), `${before} must precede ${after} in the actual imported cascade`);
}
