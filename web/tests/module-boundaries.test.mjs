import { includesCode, indexOfCode } from './code.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { checkedAttempt } from '../src/features/checkout/checkout-client.ts';
import { validatePurchaseIntent } from '../src/features/auth/purchase-intent.ts';
import { accessFailure } from '../src/lib/resource-state.ts';
import { isUncertainAssistantMutation } from '../src/features/assistant/assistant-client.ts';
test('feature and shared modules have one typed source without type-check suppression', () => {
  for (const folder of ['features', 'lib']) {
    const base = new URL(`../src/${folder}/`, import.meta.url);
    for (const name of readdirSync(base, { recursive: true }).filter(name =>
      name.endsWith('.ts')
    )) {
      const file = new URL(name.replaceAll('\\', '/'), base);
      assert.doesNotMatch(readFileSync(file, 'utf8'), /@ts-(?:nocheck|ignore|expect-error)/);
      assert.ok(!existsSync(new URL(file.href.replace(/\.ts$/, '.mjs'))));
      assert.ok(!existsSync(new URL(file.href.replace(/\.ts$/, '.d.mts'))));
    }
  }
});

test('persisted input guards reject coerced identifiers and non-string attempt keys', () => {
  const valid = {
    userId: 1,
    addressId: 2,
    note: '',
    key: 'checkout-123',
    signature: 'signature',
    startedAt: 1,
  };
  assert.deepEqual(checkedAttempt(valid), valid);
  assert.throws(() => checkedAttempt({ ...valid, key: ['checkout-123'] }));
  assert.throws(() => checkedAttempt({ ...valid, userId: '1' }));
  const intent = { path: '/products/rice', variantId: 1, quantity: 1, createdAt: 1000 };
  assert.deepEqual(validatePurchaseIntent(intent, 1000), intent);
  assert.equal(validatePurchaseIntent({ ...intent, variantId: '1' }, 1000), null);
});
test('unknown error inputs preserve strict numeric HTTP classification', () => {
  assert.equal(accessFailure({ status: 403 }), true);
  assert.equal(accessFailure({ status: '403' }), false);
  assert.equal(accessFailure(null), false);
  assert.equal(isUncertainAssistantMutation({ status: 422 }), false);
  assert.equal(isUncertainAssistantMutation({ status: '422' }), true);
});

test('domain-contract type checking follows current feature files automatically', () => {
  const cfg = JSON.parse(
    readFileSync(new URL('../tsconfig.contracts.json', import.meta.url), 'utf8')
  );
  assert.equal(cfg.compilerOptions.strict, true);
  assert.deepEqual(cfg.include, ['src/features/**/*.ts', 'src/lib/*.ts']);
  assert.ok(cfg.exclude.includes('src/features/catalog/catalog-server.ts'));
  assert.ok(existsSync(new URL('../api-origin.ts', import.meta.url)));
});

test('source checks ignore layout whitespace while retaining literal values and character offsets', () => {
  const source = "const role = 'customer';\nconst submit = role;";
  assert.ok(includesCode(source, "role='customer'"));
  assert.ok(includesCode(source, 'role="customer"'));
  assert.equal(includesCode(source, "role='staff'"), false);
  assert.equal(includesCode("const token = 'a b';", "token='ab'"), false);
  assert.equal(indexOfCode(source, 'const submit='), source.indexOf('const submit'));
});
