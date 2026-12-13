export type CatalogCategory = {
  id: number;
  name: string;
  slug: string;
  image_url: string | null;
  product_count: number;
  parent_id: number | null;
  description: string | null;
  is_featured: boolean;
};
export type CatalogVariant = {
  id: number;
  variant_name: string;
  unit_code: string;
  price: string | number;
  currency_code: string;
  compare_at_price: string | number | null;
  available_quantity: string | number;
  allow_fractional_quantity: boolean;
  is_default: boolean;
  is_available: boolean;
  package_content_quantity: string | number | null;
  package_content_unit_code: string | null;
};
export type CatalogImage = {
  id: number;
  alt_text: string | null;
  is_primary: boolean;
  sort_order: number;
  url: string | null;
};
export type CatalogProduct = {
  id: number;
  name: string;
  slug: string;
  brand: string | null;
  description: string | null;
  ingredients: string | null;
  allergen_information: string | null;
  storage_instructions: string | null;
  is_perishable: boolean;
  requires_expiry_tracking: boolean;
  is_featured: boolean;
  category: { id: number; name: string; slug: string; image_url: string | null } | null;
  images: CatalogImage[];
  variants: CatalogVariant[];
};
export type CatalogFilter = {
  page?: number;
  pageSize?: number;
  q?: string;
  category?: string;
  sortBy?: string;
};
type CatalogClientContract = {
  categories(): Promise<CatalogCategory[]>;
  products(filters?: CatalogFilter): Promise<Page<CatalogProduct>>;
  product(slug: string): Promise<CatalogProduct | null>;
};
/** Pure catalog contract / formatting logic. No credentials or browser storage. */
import { CATALOG_SORTS, safeMediaPath } from '../../lib/route-query.ts';
import {
  isRecord,
  isArray,
  isNonemptyString,
  isPositiveId,
  isPage,
  type Page,
  isNullableString,
  isNonnegativeInteger,
} from '../../lib/wire-validation.ts';

export class CatalogError extends Error {
  status: number;
  constructor(message: string, status: number = 0) {
    super(message);
    this.name = 'CatalogError';
    this.status = status;
  }
}

const decimal = (value: unknown): value is string | number =>
  (typeof value === 'string' || typeof value === 'number') &&
  String(value).trim() !== '' &&
  Number.isFinite(Number(value)) &&
  Number(value) >= 0;
function contract(pass: boolean): asserts pass {
  if (!pass) throw new CatalogError('The catalog returned an unexpected response. Please retry.');
}

export function catalogQuery({
  page = 1,
  pageSize = 24,
  q = '',
  category = '',
  sortBy = 'featured',
}: CatalogFilter = {}): string {
  const n = Number(page);
  const safePage = Number.isSafeInteger(n) && n >= 1 ? Math.min(n, 100000) : 1;
  const size = Number(pageSize);
  const safeSize = Number.isSafeInteger(size) && size >= 1 ? Math.min(size, 100) : 24;
  const params = new URLSearchParams({
    page: String(safePage),
    page_size: String(safeSize),
    sort_by: CATALOG_SORTS.includes(sortBy) ? sortBy : 'featured',
  });
  const safeSearch = String(q || '')
    .trim()
    .slice(0, 100);
  const safeCategory = String(category || '')
    .trim()
    .slice(0, 140);
  if (safeSearch) params.set('q', safeSearch);
  if (safeCategory) params.set('category', safeCategory);
  return params.toString();
}

export function chooseVariant(variants: CatalogVariant[] = []): CatalogVariant | null {
  if (!Array.isArray(variants) || variants.length === 0) return null;
  return (
    variants.find(v => v.is_default && v.is_available) ||
    variants.find(v => v.is_available) ||
    variants.find(v => v.is_default) ||
    variants[0]
  );
}
export function quantityStep(
  variant: Pick<CatalogVariant, 'allow_fractional_quantity'> | null
): number {
  return variant?.allow_fractional_quantity ? 0.001 : 1;
}
export function isOrderableVariant(variant: CatalogVariant | null): boolean {
  return Boolean(
    variant?.is_available && Number(variant.available_quantity) >= quantityStep(variant)
  );
}
export function validPurchaseQuantity(variant: CatalogVariant | null, quantity: number): boolean {
  return Boolean(
    variant &&
      isOrderableVariant(variant) &&
      Number.isFinite(quantity) &&
      quantity >= quantityStep(variant) &&
      quantity <= Number(variant.available_quantity) &&
      (variant.allow_fractional_quantity
        ? Math.abs(quantity * 1000 - Math.round(quantity * 1000)) < 1e-7
        : Number.isInteger(quantity))
  );
}
export function formatCompareAt(variant: CatalogVariant | null): string | null {
  return variant &&
    variant.compare_at_price !== null &&
    Number(variant.compare_at_price) > Number(variant.price)
    ? formatPrice(variant.compare_at_price, variant.currency_code)
    : null;
}
export function primaryMedia(images: CatalogImage[] = []): string | null {
  if (!Array.isArray(images)) return null;
  return (
    safeMediaPath(images.find(x => x?.is_primary && safeMediaPath(x?.url))?.url) ||
    safeMediaPath(images.find(x => safeMediaPath(x?.url))?.url) ||
    null
  );
}
export function formatPrice(
  price: string | number | null | undefined,
  currency: string = 'BDT'
): string | null {
  if (!decimal(price) || !isNonemptyString(currency) || !/^[A-Z]{3}$/.test(currency)) return null;
  try {
    return new Intl.NumberFormat('en-BD', {
      style: 'currency',
      currency,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(Number(price));
  } catch {
    return null;
  }
}
export function formatStock(variant: CatalogVariant | null | undefined): string {
  if (!variant) return 'No sellable variant';
  if (!variant.is_available) return 'Currently unavailable';
  if (!decimal(variant.available_quantity)) return 'Availability not confirmed';
  const amount = new Intl.NumberFormat('en-BD', { maximumFractionDigits: 3 }).format(
    Number(variant.available_quantity)
  );
  return `${amount} ${variant.unit_code} available`;
}
/** Backend requires upsert quantity to be the TOTAL cart line quantity. */
export function nextCartQuantity(
  existing: string | number,
  requested: string | number,
  {
    allow_fractional_quantity,
    available_quantity,
  }: Pick<CatalogVariant, 'allow_fractional_quantity' | 'available_quantity'>
): string {
  contract(decimal(existing) && decimal(requested) && decimal(available_quantity));
  const step = quantityStep({ allow_fractional_quantity });
  const request = Number(requested);
  const total = Number(existing) + request;
  const stock = Number(available_quantity);
  if (
    request < step ||
    (!allow_fractional_quantity && !Number.isInteger(request)) ||
    (allow_fractional_quantity &&
      Math.round(request * 1000) !== request * 1000 &&
      Math.abs(request * 1000 - Math.round(request * 1000)) > 1e-7) ||
    total > stock + 1e-8 ||
    (!allow_fractional_quantity && !Number.isInteger(total)) ||
    total <= 0
  ) {
    throw new CatalogError('Choose a valid quantity within the currently available stock.', 422);
  }
  return allow_fractional_quantity ? (Math.round(total * 1000) / 1000).toFixed(3) : String(total);
}

function checkedCategoryReference(
  x: unknown
): x is NonNullable<CatalogProduct['category']> & Record<string, unknown> {
  return (
    isRecord(x) &&
    isPositiveId(x.id) &&
    isNonemptyString(x.slug) &&
    isNonemptyString(x.name) &&
    isNullableString(x.image_url)
  );
}
function checkedCategory(x: unknown): CatalogCategory {
  contract(
    isRecord(x) &&
      checkedCategoryReference(x) &&
      isNonnegativeInteger(x.product_count) &&
      (x.parent_id === null || isPositiveId(x.parent_id)) &&
      isNullableString(x.description) &&
      typeof x.is_featured === 'boolean'
  );
  return x as CatalogCategory;
}
function checkedVariant(x: unknown): CatalogVariant {
  contract(
    isRecord(x) &&
      isPositiveId(x.id) &&
      isNonemptyString(x.variant_name) &&
      isNonemptyString(x.unit_code) &&
      decimal(x.price) &&
      isNonemptyString(x.currency_code) &&
      /^[A-Z]{3}$/.test(x.currency_code) &&
      (x.compare_at_price === null || decimal(x.compare_at_price)) &&
      (x.package_content_quantity === null || decimal(x.package_content_quantity)) &&
      isNullableString(x.package_content_unit_code) &&
      decimal(x.available_quantity) &&
      typeof x.is_available === 'boolean' &&
      typeof x.allow_fractional_quantity === 'boolean' &&
      typeof x.is_default === 'boolean'
  );
  return x as CatalogVariant;
}
function checkedProduct(x: unknown): CatalogProduct {
  contract(
    isRecord(x) &&
      isPositiveId(x.id) &&
      isNonemptyString(x.slug) &&
      isNonemptyString(x.name) &&
      isNullableString(x.description) &&
      isNullableString(x.brand) &&
      isNullableString(x.ingredients) &&
      isNullableString(x.allergen_information) &&
      isNullableString(x.storage_instructions) &&
      typeof x.is_featured === 'boolean' &&
      typeof x.is_perishable === 'boolean' &&
      typeof x.requires_expiry_tracking === 'boolean' &&
      (x.category === null || checkedCategoryReference(x.category)) &&
      isArray(x.images) &&
      isArray(x.variants)
  );
  for (const image of x.images) {
    contract(
      isRecord(image) &&
        isPositiveId(image.id) &&
        isNullableString(image.url) &&
        isNullableString(image.alt_text) &&
        typeof image.is_primary === 'boolean' &&
        Number.isSafeInteger(image.sort_order)
    );
  }
  x.variants.forEach(checkedVariant);
  return x as CatalogProduct;
}

/** Injectable transport makes real backend response formats testable without sample records. */
export function createCatalogClient(
  fetchImpl: typeof fetch,
  origin: string | null
): CatalogClientContract {
  if (typeof fetchImpl !== 'function') throw new TypeError('A fetch function is required.');
  if (origin === null) {
    const unavailable = async (): Promise<never> => {
      throw new CatalogError('The catalog service is unavailable. Please try again.', 503);
    };
    return { categories: unavailable, products: unavailable, product: unavailable };
  }
  const url = new URL(origin);
  if (
    !['http:', 'https:'].includes(url.protocol) ||
    url.username ||
    url.password ||
    url.pathname !== '/' ||
    url.search ||
    url.hash
  ) {
    throw new TypeError('Expected a validated FastAPI HTTP(S) origin.');
  }
  async function request(path: string): Promise<unknown> {
    let response;
    try {
      response = await fetchImpl(`${url.origin}/api/v1${path}`, {
        method: 'GET',
        headers: { Accept: 'application/json' },
        cache: 'no-store',
        signal: AbortSignal.timeout(10000),
      });
    } catch {
      throw new CatalogError('The catalog service is unavailable. Please try again.');
    }
    if (response.status === 404) {
      throw new CatalogError('The requested catalog item was not found.', 404);
    }
    if (!response.ok) {
      throw new CatalogError(
        'The catalog service could not complete this request.',
        response.status
      );
    }
    try {
      return await response.json();
    } catch {
      throw new CatalogError('The catalog returned an invalid response.');
    }
  }
  return Object.freeze<CatalogClientContract>({
    async categories() {
      const payload = await request('/categories');
      contract(isRecord(payload) && isArray(payload.data));
      return payload.data.map(checkedCategory);
    },
    async products(filters = {}) {
      const payload = await request(`/products?${catalogQuery(filters)}`);
      contract(isPage(payload));
      return { data: payload.data.map(checkedProduct), pagination: payload.pagination };
    },
    async product(slug) {
      if (typeof slug !== 'string' || !/^[a-zA-Z0-9_-]{1,120}$/.test(slug)) return null;
      try {
        const payload = await request(`/products/${encodeURIComponent(slug)}`);
        contract(isRecord(payload));
        return checkedProduct(payload.data);
      } catch (error) {
        if (error instanceof CatalogError && error.status === 404) return null;
        throw error;
      }
    },
  });
}
