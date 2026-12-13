import { includesCode } from './code.mjs';
import { readStyle, assertStyleOrder } from './styles.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import {
  catalogAdminQuery,
  productPayload,
  createCatalogAdminClient,
  CATALOG_PERMISSIONS,
  variantPayload,
  imageMetadata,
  imageUploadForm,
  createCatalogMediaClient,
  MEDIA_PERMISSIONS,
} from '../src/features/catalog/catalog-admin-client.ts';
const read = async filename => readFile(new URL(`../${filename}`, import.meta.url), 'utf8');
const root = 'src/features/catalog/';
const product = {
  name: 'Notebook',
  slug: 'notebook',
  category_id: '12',
  brand: 'Example',
  description: '',
  ingredients: '',
  allergen_information: '',
  storage_instructions: '',
  is_perishable: false,
  requires_expiry_tracking: false,
  is_featured: false,
};

test('product directory uses existing paginated backend filtering and no local mock data', async () => {
  const source = await read(root + 'product-admin.tsx');
  for (const token of [
    'DataTable',
    'TableFilterBar',
    'TablePager',
    'TableMessage',
    'StatusBadge',
    'CategoryPicker',
    'FocusedDialog',
    'ss-product-directory',
    'products({...filters,page})',
    'useTableFilters(defaults)',
    'createProduct(form)',
  ]) {
    assert.ok(includesCode(source, token), token);
  }
  assert.doesNotMatch(
    source,
    /Category ID \(optional\)|manager-layout|manager-table-wrap|<table|\.sort\(|mockProducts|demoProduct|seedData|localStorage/
  );
  const query = new URLSearchParams(
    catalogAdminQuery('products', {
      q: 'paper',
      category_id: '12',
      status: 'active',
      sort_by: 'name',
      featured: 'featured',
      page: 2,
    })
  );
  for (const [key, value] of [
    ['q', 'paper'],
    ['category_id', '12'],
    ['is_active', 'true'],
    ['sort_by', 'name'],
    ['is_featured', 'true'],
    ['page', '2'],
  ]) {
    assert.equal(query.get(key), value, key);
  }
});
test('product draft payload preserves typed category ID and separate publication', () => {
  const draft = productPayload(product);
  assert.equal(draft.category_id, 12);
  assert.equal(draft.slug, 'notebook');
  assert.equal('is_active' in draft, false);
  const edit = productPayload({ ...product, slug: 'unchangeable' }, { editing: true });
  assert.equal('slug' in edit, false);
  assert.throws(() => productPayload({ ...product, category_id: 'bad' }), /positive ID/);
});
test('product details organizes overview, variants, images and requires explicit publication confirmation', async () => {
  const source = await read(root + 'product-details.tsx');
  for (const token of [
    'role="tablist"',
    'role="tabpanel"',
    'aria-selected={tab===item.id}',
    'ProductVariants',
    'ProductImages',
    'ConfirmationDialog',
    'hasActiveDefault',
    'setPublished(productId,active)',
    'updateProduct(productId,form)',
    'CATALOG_PERMISSIONS.publish',
    'CATALOG_PERMISSIONS.productWrite',
  ]) {
    assert.ok(includesCode(source, token), token);
  }
  assert.doesNotMatch(
    source,
    /window\.confirm|manager-layout|localStorage|dangerouslySetInnerHTML/
  );
});
test('product fields resolve real category names via backend-backed picker', async () => {
  const source = await read(root + 'product-fields.tsx');
  for (const token of [
    'CategoryPicker',
    'Product identity',
    'Customer-facing details',
    'Catalog flags',
    'requires_expiry_tracking',
    'editing',
  ]) {
    assert.ok(includesCode(source, token), token);
  }
  assert.doesNotMatch(source, /Category ID|placeholder=.*Category #/);
});
test('variants retain authoritative validation, no deletion and a focused edit dialog', async () => {
  const source = await read(root + 'product-variants.tsx');
  for (const token of [
    'DataTable',
    'StatusBadge',
    'FocusedDialog',
    'createVariant(productId,form)',
    'updateVariant(productId,editor,form)',
    'VARIANT_UNITS',
    'PACKAGE_UNITS',
    'INVENTORY_PERMISSIONS.read',
    'MEDIA_PERMISSIONS.variants',
  ]) {
    assert.ok(includesCode(source, token), token);
  }
  assert.doesNotMatch(source, /deleteVariant|removeVariant|mockVariants|<table|manager-table-wrap/);
  const valid = {
    sku: 'U-42',
    barcode: '',
    variant_name: 'Piece',
    unit_code: 'piece',
    package_content_quantity: '',
    package_content_unit_code: '',
    price: '23.50',
    compare_at_price: '',
    reorder_level: '1',
    allow_fractional_quantity: false,
    is_default: true,
    is_active: true,
  };
  assert.equal(variantPayload(valid).price, '23.50');
  assert.throws(() => variantPayload({ ...valid, allow_fractional_quantity: true }), /Fractional/);
});
test('image library provides authenticated blob previews, revocation, real upload progress and gated mutations', async () => {
  const source = await read(root + 'product-images.tsx');
  for (const token of [
    'createCatalogMediaClient',
    'URL.createObjectURL',
    'URL.revokeObjectURL',
    'ConfirmationDialog',
    'FocusedDialog',
    'updateImage(productId,image.id',
    'deleteImage(productId,deleteTarget.id)',
    'uploadImage(productId,file,meta)',
    'Image upload in progress',
    'MAX_IMAGE_BYTES',
    'sort_order',
    'is_primary',
    'MEDIA_PERMISSIONS.images',
  ]) {
    assert.ok(includesCode(source, token), token);
  }
  assert.doesNotMatch(
    source,
    /storage_key|preview_url|localStorage|dangerouslySetInnerHTML|percentComplete|progress=100/
  );
  const meta = imageMetadata({ alt_text: 'Book cover', sort_order: 3, is_primary: true });
  assert.equal(meta.is_primary, true);
  assert.equal(meta.sort_order, 3);
  assert.throws(
    () => imageUploadForm({ name: 'huge.png', size: 6 * 1024 * 1024, type: 'image/png' }, meta),
    /JPEG, PNG or WebP/
  );
});
test('restricted staff clients cannot read or mutate products and media', async () => {
  let called = 0;
  const session = {
    request: async () => {
      called++;
      return { data: [] };
    },
  };
  const restricted = createCatalogAdminClient(session, () => []);
  await assert.rejects(restricted.products(), /permission/);
  await assert.rejects(restricted.createProduct(product), /permission/);
  await assert.rejects(restricted.setPublished(1, true), /permission/);
  const media = createCatalogMediaClient(session, () => []);
  await assert.rejects(media.variants(1), /permission/);
  await assert.rejects(media.images(1), /permission/);
  await assert.rejects(media.deleteImage(1, 1), /permission/);
  assert.equal(called, 0);
  const canRead = createCatalogAdminClient(session, () => [CATALOG_PERMISSIONS.read]);
  const canReadMedia = createCatalogMediaClient(session, () => [MEDIA_PERMISSIONS.read]);
  await assert.rejects(canRead.setPublished(1, true), /permission/);
  await assert.rejects(canReadMedia.deleteImage(1, 1), /permission/);
  assert.equal(called, 0);
});
test('scoped CSS is imported last, contains responsive layouts and focus-visible states', async () => {
  const css = readStyle('manager-workspace.css');
  assertStyleOrder('manager-workspace.css', 'manager-workspace.css');
  for (const text of [
    '.ss-product-admin',
    '.ss-product-overview-layout',
    '.ss-product-tabbar',
    '.ss-product-gallery',
    '.ss-product-image-frame',
    '@media(max-width:700px)',
    '@media(max-width:425px)',
    ':focus-visible',
    'prefers-reduced-motion',
  ]) {
    assert.ok(includesCode(css, text), text);
  }
  assert.doesNotMatch(css, /@import|url\(https?:\/\//i);
});

test('mutually exclusive editor targets share one state and preserve permission and busy gates', async () => {
  const variants = await read(root + 'product-variants.tsx');
  const images = await read(root + 'product-images.tsx');
  assert.match(variants, /useState<'create'\s*\|\s*number\s*\|\s*null>\(null\)/);
  assert.match(variants, /if\s*\(busy\s*\|\|\s*!canWrite\s*\|\|\s*editor\s*===\s*null\)\s*return/);
  assert.match(
    variants,
    /editor\s*===\s*'create'\s*\?\s*api.createVariant\(productId,\s*form\)\s*:\s*api.updateVariant\(productId,\s*editor,\s*form\)/
  );
  assert.match(variants, /onClose=\{close\}/);
  assert.match(variants, /onClick=\{close\}/);
  assert.match(images, /useState<'upload'\s*\|\s*number\s*\|\s*null>\(null\)/);
  assert.equal((images.match(/useState<ImageMetadata>/g) || []).length, 1);
  assert.match(
    images,
    /if\s*\(busy\s*\|\|\s*!canWrite\s*\|\|\s*editor\s*!==\s*'upload'\s*\|\|\s*!file\)\s*return/
  );
  assert.match(
    images,
    /if\s*\(busy\s*\|\|\s*!canWrite\s*\|\|\s*typeof editor\s*!==\s*'number'\)\s*return/
  );
  assert.match(images, /api.updateImage\(productId,\s*editor,\s*meta\)/);
  assert.match(images, /setFile\(null\);\s*setMeta\(blank\(\)\);\s*setEditor\(null\)/);
});
