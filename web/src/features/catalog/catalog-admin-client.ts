import type { ManagerSession } from '../auth/manager-session.ts';
import {
  isDecimalString,
  isRecord,
  isArray,
  isPositiveId,
  isPage,
  type Page,
  readData,
  isNullableString,
  isTimestamp,
} from '../../lib/wire-validation.ts';
export type CatalogStatus = 'all' | 'active' | 'inactive';
export type CategorySort = 'sort_order' | 'name' | 'newest';
export type ProductSort = 'newest' | 'name' | 'created_oldest';
export type CatalogFilters = {
  page?: number;
  page_size?: number;
  q?: string;
  status?: CatalogStatus;
  sort_by?: CategorySort | ProductSort;
  parent_id?: string | number | null;
  category_id?: string | number | null;
  featured?: 'all' | 'featured' | 'not_featured';
};
export interface CategoryForm {
  name: string;
  slug?: string;
  parent_id: string | number | null;
  description: string | null;
  image_url: string | null;
  sort_order: number | string;
  is_featured: boolean;
  is_active: boolean;
}
export interface ProductForm {
  name: string;
  slug?: string;
  category_id: string | number | null;
  brand: string | null;
  description: string | null;
  ingredients: string | null;
  allergen_information: string | null;
  storage_instructions: string | null;
  is_perishable: boolean;
  requires_expiry_tracking: boolean;
  is_featured: boolean;
}
export interface AdminCategory {
  id: number;
  name: string;
  slug: string;
  parent_id: number | null;
  description: string | null;
  image_url: string | null;
  sort_order: number;
  is_featured: boolean;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}
export interface AdminVariant {
  id: number;
  variant_name: string;
  sku: string | null;
  unit_code: string;
  price: string;
  is_default: boolean;
  is_active: boolean;
}
export interface AdminImage {
  id: number;
  alt_text: string | null;
  sort_order: number;
  is_primary: boolean;
  preview_url?: string | null;
}
export interface AdminProduct {
  id: number;
  name: string;
  slug: string;
  category_id: number | null;
  brand: string | null;
  description: string | null;
  ingredients: string | null;
  allergen_information: string | null;
  storage_instructions: string | null;
  is_perishable: boolean;
  requires_expiry_tracking: boolean;
  is_featured: boolean;
  is_active: boolean;
  category?: { id: number; name: string; slug: string; is_active: boolean } | null;
  variants: AdminVariant[];
  images: AdminImage[];
  created_at: string;
  updated_at: string;
}
export type AdminList<T> = Page<T>;
export interface AdminSession {
  request(
    path: string,
    options?: { method?: string; body?: unknown; signal?: AbortSignal }
  ): Promise<unknown>;
}
export interface CatalogAdminClient {
  categories(filters?: CatalogFilters): Promise<AdminList<AdminCategory>>;
  category(id: string | number): Promise<AdminCategory>;
  createCategory(form: CategoryForm): Promise<AdminCategory>;
  updateCategory(id: string | number, form: CategoryForm): Promise<AdminCategory>;
  products(filters?: CatalogFilters): Promise<AdminList<AdminProduct>>;
  product(id: string | number): Promise<AdminProduct>;
  createProduct(form: ProductForm): Promise<AdminProduct>;
  updateProduct(id: string | number, form: ProductForm): Promise<AdminProduct>;
  setPublished(id: string | number, active: boolean): Promise<AdminProduct>;
}

// FastAPI enforces catalog permissions and business rules.
export const CATALOG_PERMISSIONS: {
  readonly read: string;
  readonly categoryWrite: string;
  readonly productWrite: string;
  readonly publish: string;
} = Object.freeze({
  read: 'catalog.products.read',
  categoryWrite: 'catalog.categories.manage',
  productWrite: 'catalog.products.manage',
  publish: 'catalog.products.availability.manage',
});
const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const CATEGORY_SORT = new Set(['sort_order', 'name', 'newest']);
const PRODUCT_SORT = new Set(['newest', 'name', 'created_oldest']);
const FILTER_STATUS = new Set(['all', 'active', 'inactive']);
const PRODUCT_FILTERS = new Set(['all', 'featured', 'not_featured']);

export class CatalogAdminError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'CatalogAdminError';
  }
}
export function positiveCatalogId(value: unknown): number {
  const s = String(value ?? '').trim();
  if (!/^[1-9]\d*$/.test(s) || !Number.isSafeInteger(Number(s))) {
    throw new CatalogAdminError('Enter a valid positive ID.');
  }
  return Number(s);
}
function boundedPage(value: unknown) {
  const n = Number(value ?? 1);
  if (!Number.isSafeInteger(n) || n < 1 || n > 100000) {
    throw new CatalogAdminError('Page must be between 1 and 100000.');
  }
  return n;
}
export function catalogAdminQuery(
  kind: 'categories' | 'products',
  fields: CatalogFilters = {}
): string {
  if (kind !== 'categories' && kind !== 'products') {
    throw new CatalogAdminError('Unknown catalog section.');
  }
  const params = new URLSearchParams();
  const page = boundedPage(fields.page ?? 1);
  const size = fields.page_size ?? 20;
  if (!Number.isSafeInteger(Number(size)) || Number(size) < 1 || Number(size) > 100) {
    throw new CatalogAdminError('Invalid page size.');
  }
  params.set('page', String(page));
  params.set('page_size', String(size));
  const search = String(fields.q ?? '').trim();
  if (search.length > 100) throw new CatalogAdminError('Search cannot exceed 100 characters.');
  if (search) params.set('q', search);
  const status = fields.status ?? 'all';
  if (!FILTER_STATUS.has(status)) throw new CatalogAdminError('Invalid status filter.');
  if (status !== 'all') params.set('is_active', String(status === 'active'));
  const sort = fields.sort_by ?? (kind === 'categories' ? 'sort_order' : 'newest');
  if (!(kind === 'categories' ? CATEGORY_SORT : PRODUCT_SORT).has(sort)) {
    throw new CatalogAdminError('Invalid sort order.');
  }
  params.set('sort_by', sort);
  if (kind === 'categories') {
    if (fields.parent_id != null && String(fields.parent_id).trim() !== '') {
      params.set('parent_id', String(positiveCatalogId(fields.parent_id)));
    }
  } else {
    if (fields.category_id != null && String(fields.category_id).trim() !== '') {
      params.set('category_id', String(positiveCatalogId(fields.category_id)));
    }
    const featured = fields.featured ?? 'all';
    if (!PRODUCT_FILTERS.has(featured)) throw new CatalogAdminError('Invalid featured filter.');
    if (featured !== 'all') params.set('is_featured', String(featured === 'featured'));
  }
  return params.toString();
}
function requiredName(raw: unknown, max: number) {
  const value = String(raw ?? '')
    .trim()
    .replace(/\s+/g, ' ');
  if (!value || value.length > max) {
    throw new CatalogAdminError(`Name is required (maximum ${max} characters).`);
  }
  return value;
}
function optionalText(raw: unknown, max: number) {
  const val = String(raw ?? '').trim();
  if (val.length > max) throw new CatalogAdminError(`Text cannot exceed ${max} characters.`);
  return val || null;
}
function optionalId(raw: unknown) {
  return raw == null || String(raw).trim() === '' ? null : positiveCatalogId(raw);
}
function slug(raw: unknown, max: number) {
  const text = String(raw ?? '').trim();
  if (text.length > max || !SLUG.test(text)) {
    throw new CatalogAdminError('Slug must be lowercase words separated by single hyphens.');
  }
  return text;
}
function categoryImage(raw: unknown) {
  const value = optionalText(raw, 2048);
  if (value === null) return null;
  if (
    !value.startsWith('/media/') ||
    value.includes('//') ||
    /[\\%?#\s]/.test(value) ||
    value.endsWith('/') ||
    value.split('/').some(part => part === '.' || part === '..')
  ) {
    throw new CatalogAdminError('Category image must be a first-party /media/ path.');
  }
  return value;
}
export function categoryPayload(
  form: CategoryForm,
  { editing = false }: { editing?: boolean } = {}
): Record<string, unknown> {
  const order = Number(form.sort_order ?? 0);
  if (!Number.isSafeInteger(order)) {
    throw new CatalogAdminError('Sort order must be a whole number.');
  }
  const result = {
    name: requiredName(form.name, 120),
    parent_id: optionalId(form.parent_id),
    description: optionalText(form.description, 4000),
    image_url: categoryImage(form.image_url),
    sort_order: order,
    is_featured: form.is_featured === true,
    is_active: form.is_active === true,
  };
  return editing ? result : { ...result, slug: slug(form.slug, 140) };
}
export function productPayload(
  form: ProductForm,
  { editing = false }: { editing?: boolean } = {}
): Record<string, unknown> {
  const result = {
    name: requiredName(form.name, 180),
    category_id: optionalId(form.category_id),
    brand: optionalText(form.brand, 120),
    description: optionalText(form.description, 12000),
    ingredients: optionalText(form.ingredients, 12000),
    allergen_information: optionalText(form.allergen_information, 12000),
    storage_instructions: optionalText(form.storage_instructions, 12000),
    is_perishable: form.is_perishable === true,
    requires_expiry_tracking: form.requires_expiry_tracking === true,
    is_featured: form.is_featured === true,
  };
  return editing ? result : { ...result, slug: slug(form.slug, 200) };
}
function itemError(): never {
  throw new CatalogAdminError('Invalid catalog item response from API.');
}
function baseItem(value: unknown): Record<string, unknown> {
  if (!isRecord(value) || !isPositiveId(value.id) || typeof value.name !== 'string') itemError();
  return value;
}
function categoryRecord(value: unknown): AdminCategory {
  const x = baseItem(value);
  if (
    typeof x.slug !== 'string' ||
    !(x.parent_id === null || isPositiveId(x.parent_id)) ||
    !isNullableString(x.description) ||
    !isNullableString(x.image_url) ||
    !Number.isSafeInteger(x.sort_order) ||
    typeof x.is_featured !== 'boolean' ||
    typeof x.is_active !== 'boolean' ||
    !isTimestamp(x.created_at) ||
    !isTimestamp(x.updated_at)
  ) {
    itemError();
  }
  return x as unknown as AdminCategory;
}
export function safeCatalogProduct(product: unknown): AdminProduct {
  const x = baseItem(product);
  if (
    typeof x.slug !== 'string' ||
    !(x.category_id === null || isPositiveId(x.category_id)) ||
    ![x.brand, x.description, x.ingredients, x.allergen_information, x.storage_instructions].every(
      isNullableString
    ) ||
    ![x.is_perishable, x.requires_expiry_tracking, x.is_featured, x.is_active].every(
      v => typeof v === 'boolean'
    ) ||
    !isTimestamp(x.created_at) ||
    !isTimestamp(x.updated_at) ||
    !isArray(x.images) ||
    !isArray(x.variants)
  ) {
    itemError();
  }
  if (
    x.category != null &&
    (!isRecord(x.category) ||
      !isPositiveId(x.category.id) ||
      typeof x.category.name !== 'string' ||
      typeof x.category.slug !== 'string' ||
      typeof x.category.is_active !== 'boolean')
  ) {
    itemError();
  }
  for (const v of x.variants) {
    if (
      !isRecord(v) ||
      !isPositiveId(v.id) ||
      typeof v.variant_name !== 'string' ||
      !isNullableString(v.sku) ||
      typeof v.unit_code !== 'string' ||
      !isDecimalString(v.price) ||
      typeof v.is_default !== 'boolean' ||
      typeof v.is_active !== 'boolean'
    ) {
      itemError();
    }
  }
  // Never retain the private backend storage key.
  const images = x.images.map(image => {
    if (
      !isRecord(image) ||
      !isPositiveId(image.id) ||
      !isNullableString(image.alt_text) ||
      !Number.isSafeInteger(image.sort_order) ||
      typeof image.is_primary !== 'boolean' ||
      (image.preview_url !== undefined && !isNullableString(image.preview_url))
    ) {
      itemError();
    }
    const safe = { ...image };
    delete safe.storage_key;
    return safe as unknown as AdminImage;
  });
  return { ...x, images, variants: x.variants } as unknown as AdminProduct;
}
function resultItem<T>(payload: unknown, parse: (value: unknown) => T, expectedId?: number): T {
  const value = readData(payload);
  if (expectedId !== undefined && baseItem(value).id !== expectedId) itemError();
  return parse(value);
}
function resultList<T>(payload: unknown, parse: (value: unknown) => T): AdminList<T> {
  if (!isPage(payload)) throw new CatalogAdminError('Invalid catalog list response from API.');
  return { data: payload.data.map(parse), pagination: payload.pagination };
}
export function catalogErrorMessage(error: unknown): string {
  if (error instanceof Error && typeof error.message === 'string' && error.message.trim()) {
    return error.message;
  }
  return 'The operation could not be completed. Please retry.';
}
export function createCatalogAdminClient(
  session: AdminSession,
  getPermissions: () => readonly string[]
): CatalogAdminClient {
  if (!session || typeof session.request !== 'function' || typeof getPermissions !== 'function') {
    throw new CatalogAdminError('A manager session is required.');
  }
  const requireRight = (right: string) => {
    if (!getPermissions().includes(right)) {
      throw new CatalogAdminError('You do not have permission for this catalog operation.');
    }
  };
  const req = session.request.bind(session);
  const id = positiveCatalogId;
  return Object.freeze<CatalogAdminClient>({
    async categories(filters = {}) {
      requireRight(CATALOG_PERMISSIONS.read);
      return resultList(
        await req('/admin/catalog/categories?' + catalogAdminQuery('categories', filters)),
        categoryRecord
      );
    },
    async category(categoryId) {
      requireRight(CATALOG_PERMISSIONS.read);
      return resultItem(
        await req(`/admin/catalog/categories/${id(categoryId)}`),
        categoryRecord,
        id(categoryId)
      );
    },
    async createCategory(form) {
      requireRight(CATALOG_PERMISSIONS.categoryWrite);
      return resultItem(
        await req('/admin/catalog/categories', { method: 'POST', body: categoryPayload(form) }),
        categoryRecord
      );
    },
    async updateCategory(categoryId, form) {
      requireRight(CATALOG_PERMISSIONS.categoryWrite);
      return resultItem(
        await req(`/admin/catalog/categories/${id(categoryId)}`, {
          method: 'PATCH',
          body: categoryPayload(form, { editing: true }),
        }),
        categoryRecord,
        id(categoryId)
      );
    },
    async products(filters = {}) {
      requireRight(CATALOG_PERMISSIONS.read);
      return resultList(
        await req('/admin/catalog/products?' + catalogAdminQuery('products', filters)),
        safeCatalogProduct
      );
    },
    async product(productId) {
      requireRight(CATALOG_PERMISSIONS.read);
      return resultItem(
        await req(`/admin/catalog/products/${id(productId)}`),
        safeCatalogProduct,
        id(productId)
      );
    },
    async createProduct(form) {
      requireRight(CATALOG_PERMISSIONS.productWrite);
      return resultItem(
        await req('/admin/catalog/products', { method: 'POST', body: productPayload(form) }),
        safeCatalogProduct
      );
    },
    async updateProduct(productId, form) {
      requireRight(CATALOG_PERMISSIONS.productWrite);
      return resultItem(
        await req(`/admin/catalog/products/${id(productId)}`, {
          method: 'PATCH',
          body: productPayload(form, { editing: true }),
        }),
        safeCatalogProduct,
        id(productId)
      );
    },
    async setPublished(productId, active) {
      requireRight(CATALOG_PERMISSIONS.publish);
      if (typeof active !== 'boolean') {
        throw new CatalogAdminError('Published state must be true or false.');
      }
      return resultItem(
        await req(`/admin/catalog/products/${id(productId)}/availability`, {
          method: 'PATCH',
          body: { is_active: active },
        }),
        safeCatalogProduct,
        id(productId)
      );
    },
  });
}

export interface VariantForm {
  sku: string;
  barcode: string | null;
  variant_name: string;
  unit_code: string;
  package_content_quantity: string | null;
  package_content_unit_code: string | null;
  price: string;
  compare_at_price: string | null;
  reorder_level: string;
  allow_fractional_quantity: boolean;
  is_default: boolean;
  is_active: boolean;
}
export interface VariantRecord extends Omit<VariantForm, 'sku'> {
  id: number;
  product_id: number;
  sku: string | null;
}
export interface ImageMetadata {
  alt_text: string | null;
  sort_order: number | string;
  is_primary: boolean;
}
export interface ImageRecord {
  id: number;
  product_id: number;
  alt_text: string | null;
  sort_order: number;
  is_primary: boolean;
  preview_path: string;
}
type CatalogMediaClientContract = {
  variants(productId: number): Promise<VariantRecord[]>;
  variant(productId: number, variantId: number): Promise<VariantRecord>;
  createVariant(productId: number, form: VariantForm): Promise<VariantRecord>;
  updateVariant(productId: number, variantId: number, form: VariantForm): Promise<VariantRecord>;
  images(productId: number): Promise<ImageRecord[]>;
  uploadImage(productId: number, file: File, metadata: ImageMetadata): Promise<ImageRecord>;
  updateImage(productId: number, imageId: number, metadata: ImageMetadata): Promise<ImageRecord>;
  deleteImage(productId: number, imageId: number): Promise<void>;
  preview(productId: number, imageId: number): Promise<Blob>;
};
// Validate variant and image responses before displaying them.
export const MEDIA_PERMISSIONS: {
  readonly read: string;
  readonly variants: string;
  readonly images: string;
} = Object.freeze({
  read: 'catalog.products.read',
  variants: 'catalog.variants.manage',
  images: 'catalog.products.manage',
});
export const VARIANT_UNITS: readonly string[] = Object.freeze([
  'piece',
  'pack',
  'dozen',
  'g',
  'kg',
  'ml',
  'l',
  'bottle',
  'can',
  'box',
]);
export const PACKAGE_UNITS: readonly string[] = Object.freeze(['piece', 'g', 'kg', 'ml', 'l']);
export const MAX_IMAGE_BYTES: number = 5 * 1024 * 1024;
const MIME_TYPES = new Set(['image/jpeg', 'image/png', 'image/webp']);
const DECIMAL = /^(?:0|[1-9]\d*)(?:\.\d+)?$/;
function numberText(value: unknown, places: number, { required = false, positive = false } = {}) {
  const s = String(value ?? '').trim();
  if (!s) {
    if (required) throw new CatalogAdminError('A numeric field is required.');
    return null;
  }
  if (!DECIMAL.test(s)) throw new CatalogAdminError('Enter a nonnegative decimal number.');
  const [whole, fraction = ''] = s.split('.');
  if (
    fraction.length > places ||
    whole.length > 12 - places ||
    whole.length + fraction.length > 12
  ) {
    throw new CatalogAdminError(`Maximum ${places} decimal places and 12 digits.`);
  }
  if (positive && !/[1-9]/.test(whole + fraction)) {
    throw new CatalogAdminError('Value must be greater than zero.');
  }
  return s;
}
function textField(value: unknown, max: number, { required = false } = {}) {
  const text = String(value ?? '').trim();
  if (text.length > max || (required && !text)) {
    throw new CatalogAdminError(
      `Enter ${required ? 'a required ' : ''}text of at most ${max} characters.`
    );
  }
  return text || null;
}
function wholeNumber(value: unknown) {
  const x = Number(value);
  if (!Number.isSafeInteger(x)) throw new CatalogAdminError('Sort order must be a whole number.');
  return x;
}
function flag(value: unknown) {
  return value === true;
}
export function variantPayload(f: VariantForm): Record<string, unknown> {
  if (!VARIANT_UNITS.includes(f.unit_code)) throw new CatalogAdminError('Select a supported unit.');
  const unit = f.unit_code;
  const packageContentQuantity = numberText(f.package_content_quantity, 3, { positive: true });
  const packageUnit = f.package_content_unit_code || null;
  if (
    (packageContentQuantity === null) !== (packageUnit === null) ||
    (packageUnit !== null && !PACKAGE_UNITS.includes(packageUnit)) ||
    (unit === 'pack' && packageContentQuantity === null)
  ) {
    throw new CatalogAdminError(
      'Package quantity and a supported package unit are required together for packs.'
    );
  }
  if (flag(f.allow_fractional_quantity) && !['g', 'kg', 'ml', 'l'].includes(unit)) {
    throw new CatalogAdminError('Fractional sale quantities require weight or volume units.');
  }
  const price = numberText(f.price, 2, { required: true });
  const compare = numberText(f.compare_at_price, 2);
  if (compare !== null && Number(compare) < Number(price)) {
    throw new CatalogAdminError('Compare-at price cannot be less than price.');
  }
  return {
    sku: textField(f.sku, 80, { required: true }),
    barcode: textField(f.barcode, 80),
    variant_name: textField(f.variant_name, 150, { required: true }),
    unit_code: unit,
    package_content_quantity: packageContentQuantity,
    package_content_unit_code: packageUnit,
    price,
    compare_at_price: compare,
    reorder_level: numberText(f.reorder_level ?? '0', 3, { required: true }),
    allow_fractional_quantity: flag(f.allow_fractional_quantity),
    is_default: flag(f.is_default),
    is_active: flag(f.is_active),
  };
}
export function imageMetadata(f: ImageMetadata): {
  alt_text: string | null;
  sort_order: number;
  is_primary: boolean;
} {
  return {
    alt_text: textField(f.alt_text, 255),
    sort_order: wholeNumber(f.sort_order),
    is_primary: flag(f.is_primary),
  };
}
export function imageUploadForm(file: File, metadata: ImageMetadata): FormData {
  if (
    !file ||
    typeof file.size !== 'number' ||
    !MIME_TYPES.has(file.type) ||
    file.size === 0 ||
    file.size > MAX_IMAGE_BYTES ||
    typeof file.name !== 'string' ||
    !/\.(jpe?g|png|webp)$/i.test(file.name)
  ) {
    throw new CatalogAdminError(
      'Choose a JPEG, PNG or WebP image (1 byte–5 MiB) with a matching filename.'
    );
  }
  const fields = imageMetadata(metadata);
  const form = new FormData();
  form.append('file', file, file.name);
  form.append('alt_text', fields.alt_text ?? '');
  form.append('sort_order', String(fields.sort_order));
  form.append('is_primary', String(fields.is_primary));
  return form;
}
export function safeAdminVariant(
  value: unknown,
  productId: number | null = null,
  expectedId?: number
): VariantRecord {
  if (
    !isRecord(value) ||
    !isPositiveId(value.id) ||
    !isPositiveId(value.product_id) ||
    (productId !== null && value.product_id !== productId) ||
    (expectedId !== undefined && value.id !== expectedId) ||
    typeof value.variant_name !== 'string' ||
    typeof value.unit_code !== 'string' ||
    !isNullableString(value.sku) ||
    !isNullableString(value.barcode) ||
    !(value.package_content_quantity === null || isDecimalString(value.package_content_quantity)) ||
    !isNullableString(value.package_content_unit_code) ||
    !isDecimalString(value.price) ||
    !(value.compare_at_price === null || isDecimalString(value.compare_at_price)) ||
    !isDecimalString(value.reorder_level) ||
    typeof value.allow_fractional_quantity !== 'boolean' ||
    typeof value.is_default !== 'boolean' ||
    typeof value.is_active !== 'boolean'
  ) {
    throw new CatalogAdminError('Malformed variant response.');
  }
  return {
    id: value.id,
    product_id: value.product_id,
    sku: value.sku,
    barcode: value.barcode,
    variant_name: value.variant_name,
    unit_code: value.unit_code,
    package_content_quantity: value.package_content_quantity,
    package_content_unit_code: value.package_content_unit_code,
    price: value.price,
    compare_at_price: value.compare_at_price,
    reorder_level: value.reorder_level,
    allow_fractional_quantity: value.allow_fractional_quantity,
    is_default: value.is_default,
    is_active: value.is_active,
  };
}
export function safeAdminImage(
  value: unknown,
  productId: number,
  expectedId?: number
): ImageRecord {
  if (
    !isRecord(value) ||
    !isPositiveId(value.id) ||
    value.product_id !== productId ||
    (expectedId !== undefined && value.id !== expectedId) ||
    !isNullableString(value.alt_text) ||
    typeof value.sort_order !== 'number' ||
    !Number.isSafeInteger(value.sort_order) ||
    typeof value.is_primary !== 'boolean'
  ) {
    throw new CatalogAdminError('Malformed image response.');
  }
  return {
    id: value.id,
    product_id: productId,
    alt_text: value.alt_text,
    sort_order: value.sort_order,
    is_primary: value.is_primary,
    preview_path: `/admin/catalog/products/${productId}/images/${value.id}/content`,
  };
}
export function createCatalogMediaClient(
  session: ManagerSession,
  getPermissions: () => readonly string[]
): CatalogMediaClientContract {
  if (!session || typeof session.request !== 'function' || typeof getPermissions !== 'function') {
    throw new CatalogAdminError('A manager session is required.');
  }
  const check = (right: string) => {
    if (!getPermissions().includes(right)) {
      throw new CatalogAdminError('You do not have permission to perform this operation.');
    }
  };
  const base = (id: number) => `/admin/catalog/products/${positiveCatalogId(id)}`;
  const request = session.request.bind(session);
  const list = <T>(response: unknown, normalizer: (x: unknown) => T): T[] => {
    const data = readData(response);
    if (!isArray(data)) throw new CatalogAdminError('Malformed list response.');
    return data.map(normalizer);
  };
  return Object.freeze<CatalogMediaClientContract>({
    async variants(productId) {
      check(MEDIA_PERMISSIONS.read);
      const pid = positiveCatalogId(productId);
      return list(await request(base(pid) + '/variants'), x => safeAdminVariant(x, pid));
    },
    async variant(productId, variantId) {
      check(MEDIA_PERMISSIONS.read);
      const pid = positiveCatalogId(productId);
      return safeAdminVariant(
        readData(await request(base(pid) + `/variants/${positiveCatalogId(variantId)}`)),
        pid,
        positiveCatalogId(variantId)
      );
    },
    async createVariant(productId, form) {
      check(MEDIA_PERMISSIONS.variants);
      const pid = positiveCatalogId(productId);
      return safeAdminVariant(
        readData(
          await request(base(pid) + '/variants', { method: 'POST', body: variantPayload(form) })
        ),
        pid
      );
    },
    async updateVariant(productId, variantId, form) {
      check(MEDIA_PERMISSIONS.variants);
      const pid = positiveCatalogId(productId);
      return safeAdminVariant(
        readData(
          await request(base(pid) + `/variants/${positiveCatalogId(variantId)}`, {
            method: 'PATCH',
            body: variantPayload(form),
          })
        ),
        pid,
        positiveCatalogId(variantId)
      );
    },
    async images(productId) {
      check(MEDIA_PERMISSIONS.read);
      const pid = positiveCatalogId(productId);
      return list(await request(base(pid) + '/images'), x => safeAdminImage(x, pid));
    },
    async uploadImage(productId, file, metadata) {
      check(MEDIA_PERMISSIONS.images);
      const pid = positiveCatalogId(productId);
      return safeAdminImage(
        readData(
          await request(base(pid) + '/images', {
            method: 'POST',
            body: imageUploadForm(file, metadata),
          })
        ),
        pid
      );
    },
    async updateImage(productId, imageId, metadata) {
      check(MEDIA_PERMISSIONS.images);
      const pid = positiveCatalogId(productId);
      return safeAdminImage(
        readData(
          await request(base(pid) + `/images/${positiveCatalogId(imageId)}`, {
            method: 'PATCH',
            body: imageMetadata(metadata),
          })
        ),
        pid,
        positiveCatalogId(imageId)
      );
    },
    async deleteImage(productId, imageId) {
      check(MEDIA_PERMISSIONS.images);
      await request(base(productId) + `/images/${positiveCatalogId(imageId)}`, {
        method: 'DELETE',
      });
    },
    async preview(productId, imageId) {
      check(MEDIA_PERMISSIONS.read);
      const blob = await request(
        base(productId) + `/images/${positiveCatalogId(imageId)}/content`,
        { responseType: 'blob' }
      );
      if (
        !(blob instanceof Blob) ||
        !MIME_TYPES.has(blob.type) ||
        blob.size === 0 ||
        blob.size > MAX_IMAGE_BYTES
      ) {
        throw new CatalogAdminError('Image preview was unavailable or had an unsupported format.');
      }
      return blob;
    },
  });
}
