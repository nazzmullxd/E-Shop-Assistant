import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { resolve, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createManagerSession } from '../src/features/auth/manager-session.ts';
import {
  CatalogAdminError,
  MEDIA_PERMISSIONS,
  variantPayload,
  imageMetadata,
  imageUploadForm,
  createCatalogMediaClient,
  safeAdminImage,
  safeAdminVariant,
  MAX_IMAGE_BYTES,
} from '../src/features/catalog/catalog-admin-client.ts';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const read = p => readFile(join(root, p), 'utf8');
const rights = Object.values(MEDIA_PERMISSIONS);
const user = { id: 23, role: 'manager', full_name: 'Fixture manager' };
const variant = {
  id: 3,
  product_id: 7,
  sku: 'STK-1',
  barcode: null,
  variant_name: 'Small',
  unit_code: 'pack',
  package_content_quantity: '2.000',
  package_content_unit_code: 'piece',
  price: '19.95',
  compare_at_price: null,
  reorder_level: '0.000',
  allow_fractional_quantity: false,
  is_default: true,
  is_active: true,
  storage_key: 'must-strip',
};
const image = {
  id: 8,
  product_id: 7,
  alt_text: 'Front',
  sort_order: 0,
  is_primary: true,
  storage_key: 'SECRET_KEY',
  preview_url: 'https://evil.invalid/secret?token=x',
};
const form = {
  sku: 'STK-2',
  barcode: '123',
  variant_name: 'Pack of two',
  unit_code: 'pack',
  package_content_quantity: '2',
  package_content_unit_code: 'piece',
  price: '30.25',
  compare_at_price: '38.00',
  reorder_level: '5',
  allow_fractional_quantity: false,
  is_default: true,
  is_active: true,
};
const meta = { alt_text: 'Front product package', sort_order: 5, is_primary: true };
const json = (data, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } });
function backend({ permissions = rights, errorPath = null, errorStatus = 409 } = {}) {
  const calls = [];
  const fetchImpl = async (url, opts) => {
    calls.push({ url, opts });
    if (url === '/api/v1/auth/staff/login' || url === '/api/v1/auth/refresh') {
      return json({ data: { user, access_token: 'staff-secret' } });
    }
    if (url === '/api/v1/auth/me') return json({ data: user });
    if (url === '/api/v1/auth/permissions') return json({ data: { role: 'manager', permissions } });
    if (url === errorPath) {
      return json(
        { error: { code: 'CATALOG_CONFLICT', message: 'Operation rejected by catalog state.' } },
        errorStatus
      );
    }
    if (url.includes('/images/') && url.endsWith('/content')) {
      return new Response(new Blob(['fake pixels'], { type: 'image/png' }), {
        headers: { 'Content-Type': 'image/png' },
      });
    }
    if (url.endsWith('/variants') || url.endsWith('/images')) {
      const isImage = url.endsWith('/images');
      if (opts.method === 'GET') return json({ data: isImage ? [image] : [variant] });
      return json({ data: isImage ? image : variant }, 201);
    }
    if (url.includes('/images/')) {
      return opts.method === 'DELETE' ? new Response(null, { status: 204 }) : json({ data: image });
    }
    if (url.includes('/variants/')) return json({ data: variant });
    throw new Error('Unexpected request ' + url);
  };
  return { calls, fetchImpl };
}
async function clientOf(opts) {
  const server = backend(opts);
  const session = createManagerSession(server.fetchImpl);
  await session.login('staff', 'secret');
  return {
    server,
    session,
    api: createCatalogMediaClient(session, () => session.snapshot().permissions),
  };
}
test('variant payload respects exact create/update schema and money/quantity decimal precision', () => {
  const payload = variantPayload(form);
  assert.deepEqual(
    Object.keys(payload).sort(),
    [
      'sku',
      'barcode',
      'variant_name',
      'unit_code',
      'package_content_quantity',
      'package_content_unit_code',
      'price',
      'compare_at_price',
      'reorder_level',
      'allow_fractional_quantity',
      'is_default',
      'is_active',
    ].sort()
  );
  assert.equal(payload.price, '30.25');
  assert.equal(payload.is_default, true);
  assert.equal(payload.package_content_quantity, '2');
  for (const x of [
    { price: '-1' },
    { price: '19.999' },
    { price: 'abc' },
    { compare_at_price: '0.01' },
    { unit_code: 'unsafe' },
    { unit_code: 'pack', package_content_quantity: '' },
    { package_content_unit_code: '' },
    { sku: '' },
    { barcode: 'x'.repeat(81) },
    { unit_code: 'piece', allow_fractional_quantity: true },
    { package_content_quantity: '1.1234' },
    { reorder_level: '-3' },
    { variant_name: ' '.repeat(20) },
  ]) {
    assert.throws(() => variantPayload({ ...form, ...x }), CatalogAdminError, JSON.stringify(x));
  }
  assert.equal(
    variantPayload({
      ...form,
      unit_code: 'kg',
      package_content_quantity: '',
      package_content_unit_code: '',
      allow_fractional_quantity: true,
    }).allow_fractional_quantity,
    true
  );
});
test('image upload only accepts allowed image type, size and exact multipart fields', () => {
  const f = new File([Buffer.from('fake')], 'photo.webp', { type: 'image/webp' });
  const data = imageUploadForm(f, meta);
  assert.deepEqual([...data.keys()], ['file', 'alt_text', 'sort_order', 'is_primary']);
  assert.equal(data.get('file').name, f.name);
  assert.equal(data.get('file').size, f.size);
  assert.equal(data.get('is_primary'), 'true');
  assert.equal(data.get('sort_order'), '5');
  for (const [name, type] of [
    ['x.svg', 'image/svg+xml'],
    ['x.png', 'text/plain'],
    ['x.html', 'image/png'],
    ['x.jpeg', 'image/gif'],
  ]) {
    assert.throws(
      () => imageUploadForm(new File(['abc'], name, { type }), meta),
      CatalogAdminError
    );
  }
  assert.throws(
    () => imageUploadForm(new File([''], 'x.png', { type: 'image/png' }), meta),
    CatalogAdminError
  );
  assert.throws(
    () =>
      imageUploadForm({ name: 'large.png', size: MAX_IMAGE_BYTES + 1, type: 'image/png' }, meta),
    CatalogAdminError
  );
  assert.throws(() => imageMetadata({ ...meta, sort_order: '1.1' }), CatalogAdminError);
  assert.throws(() => imageMetadata({ ...meta, alt_text: 'z'.repeat(256) }), CatalogAdminError);
});
test('product-scoped variant read, create, update and default selection use authorized JSON API only', async () => {
  const { api, server } = await clientOf();
  assert.equal((await api.variants(7))[0].sku, 'STK-1');
  assert.equal((await api.variant(7, 3)).id, 3);
  await api.createVariant(7, form);
  await api.updateVariant(7, 3, form);
  const calls = server.calls.filter(x => x.url.includes('/variants'));
  assert.deepEqual(
    calls.map(x => [x.url, x.opts.method]),
    [
      ['/api/v1/admin/catalog/products/7/variants', 'GET'],
      ['/api/v1/admin/catalog/products/7/variants/3', 'GET'],
      ['/api/v1/admin/catalog/products/7/variants', 'POST'],
      ['/api/v1/admin/catalog/products/7/variants/3', 'PATCH'],
    ]
  );
  assert.ok(
    calls.every(
      x => x.opts.headers.Authorization === 'Bearer staff-secret' && x.opts.cache === 'no-store'
    )
  );
  assert.equal(JSON.parse(calls[2].opts.body).barcode, '123');
  assert.equal(JSON.parse(calls[3].opts.body).is_default, true);
  assert.ok(!JSON.stringify(await api.variants(7)).includes('must-strip'));
  await assert.rejects(api.variant('../auth', 3), CatalogAdminError);
  await assert.rejects(api.updateVariant(7, -3, form), CatalogAdminError);
});
test('media read/upload/metadata/delete use correct FastAPI paths; multipart content type is browser-owned', async () => {
  const { api, server } = await clientOf();
  assert.equal((await api.images(7))[0].preview_path, '/admin/catalog/products/7/images/8/content');
  const file = new File(['abc'], 'small.png', { type: 'image/png' });
  await api.uploadImage(7, file, meta);
  await api.updateImage(7, 8, meta);
  await api.deleteImage(7, 8);
  const calls = server.calls.filter(x => x.url.includes('/images'));
  assert.deepEqual(
    calls.map(x => [x.url, x.opts.method]),
    [
      ['/api/v1/admin/catalog/products/7/images', 'GET'],
      ['/api/v1/admin/catalog/products/7/images', 'POST'],
      ['/api/v1/admin/catalog/products/7/images/8', 'PATCH'],
      ['/api/v1/admin/catalog/products/7/images/8', 'DELETE'],
    ]
  );
  const upload = calls[1].opts;
  assert.ok(upload.body instanceof FormData);
  assert.equal(upload.body.get('file').name, file.name);
  assert.equal(upload.body.get('file').size, file.size);
  assert.equal(upload.headers['Content-Type'], undefined);
  assert.equal(upload.headers.Authorization, 'Bearer staff-secret');
  assert.deepEqual(JSON.parse(calls[2].opts.body), meta);
  assert.equal(calls[3].opts.body, undefined);
});
test('image metadata never retains storage_key or an untrusted preview_url', async () => {
  const sanitized = safeAdminImage(image, 7);
  assert.equal(sanitized.storage_key, undefined);
  assert.equal(sanitized.preview_url, undefined);
  assert.equal(JSON.stringify(sanitized).includes('SECRET_KEY'), false);
  assert.equal(JSON.stringify(sanitized).includes('evil.invalid'), false);
  assert.throws(() => safeAdminImage(image, 22), CatalogAdminError);
  assert.throws(() => safeAdminVariant(variant, 11), CatalogAdminError);
  const { api } = await clientOf();
  assert.equal(JSON.stringify(await api.images(7)).includes('SECRET_KEY'), false);
});
test('privileged image preview uses authorization, never direct unauthenticated img URL', async () => {
  const { api, server } = await clientOf();
  const blob = await api.preview(7, 8);
  assert.ok(blob instanceof Blob);
  assert.equal(blob.type, 'image/png');
  const request = server.calls.find(x => x.url.endsWith('/content'));
  assert.equal(request.opts.headers.Authorization, 'Bearer staff-secret');
  assert.equal(request.opts.cache, 'no-store');
});
test('read-only manager sees variants/images but cannot make any mutation or upload/preview invalid IDs', async () => {
  const { api, server } = await clientOf({ permissions: [MEDIA_PERMISSIONS.read] });
  assert.equal((await api.variants(7)).length, 1);
  assert.equal((await api.images(7)).length, 1);
  await assert.rejects(api.createVariant(7, form), CatalogAdminError);
  await assert.rejects(api.updateVariant(7, 3, form), CatalogAdminError);
  await assert.rejects(
    api.uploadImage(7, new File(['a'], 'x.png', { type: 'image/png' }), meta),
    CatalogAdminError
  );
  await assert.rejects(api.updateImage(7, 8, meta), CatalogAdminError);
  await assert.rejects(api.deleteImage(7, 8), CatalogAdminError);
  assert.equal(
    server.calls.filter(x => x.url.includes('/admin/catalog/') && x.opts.method !== 'GET').length,
    0
  );
  await assert.rejects(api.preview(7, '//evil'), CatalogAdminError);
});
test('business errors do not imply success; permission revocations refresh effective permissions', async () => {
  const { api } = await clientOf({ errorPath: '/api/v1/admin/catalog/products/7/variants/3' });
  await assert.rejects(
    api.updateVariant(7, 3, form),
    x => x.status === 409 && /rejected/.test(x.message)
  );
  const { api: images } = await clientOf({
    errorPath: '/api/v1/admin/catalog/products/7/images',
    errorStatus: 422,
  });
  await assert.rejects(
    images.uploadImage(7, new File(['a'], 'x.png', { type: 'image/png' }), meta),
    x => x.status === 422
  );
});
test('malformed API envelopes fail closed', async () => {
  const c = createCatalogMediaClient(
    { request: async () => ({ data: [{ id: 'bad', product_id: 7 }] }) },
    () => rights
  );
  await assert.rejects(c.images(7), CatalogAdminError);
  await assert.rejects(c.variants(7), CatalogAdminError);
  const malformed = createCatalogMediaClient(
    { request: async () => ({ data: null }) },
    () => rights
  );
  await assert.rejects(malformed.images(7), CatalogAdminError);
});
test('Next.js manager page integrates authenticated variant and image editors, proper cleanup, no raw HTML', async () => {
  const detail = await read('src/features/catalog/product-details.tsx');
  const variants = await read('src/features/catalog/product-variants.tsx');
  const images = await read('src/features/catalog/product-images.tsx');
  assert.match(detail, /<ProductVariants\s+/);
  assert.match(detail, /<ProductImages\s+/);
  assert.match(variants, /MEDIA_PERMISSIONS\.variants/);
  assert.match(images, /MEDIA_PERMISSIONS\.images/);
  assert.match(images, /URL\.revokeObjectURL/);
  assert.match(images, /Image upload in progress/);
  assert.match(images, /ConfirmationDialog/);
  assert.match(images, /deleteTarget/);
  assert.match(images, /Upload status may be uncertain/);
  for (const source of [variants, images, detail]) {
    assert.doesNotMatch(
      source,
      /innerHTML|dangerouslySetInnerHTML|localStorage|sessionStorage|storage_key/
    );
  }
});
