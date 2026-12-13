import type { CatalogVariant } from '../catalog/catalog-client.ts';
import {
  isRecord,
  isPositiveId,
  isNonemptyString,
  isTimestamp,
  isMember,
  isPositiveQuantity,
} from '../../lib/wire-validation.ts';
export type CartAvailability = 'available' | 'insufficient_stock' | 'out_of_stock' | 'inactive';
export type CartBlockerCode =
  | 'empty_cart'
  | 'inactive_product'
  | 'out_of_stock'
  | 'insufficient_stock'
  | 'invalid_quantity'
  | 'unpriced_item';
export type CartLine = {
  variant_id: number;
  product_id: number;
  product_name: string;
  variant_name: string;
  unit_code: string;
  quantity: string;
  currency: 'BDT';
  unit_price: string;
  line_total: string;
  availability: CartAvailability;
  available_quantity: string;
};
export type CartRead = {
  cart_id: number | null;
  status: 'active';
  currency: 'BDT';
  items: CartLine[];
  subtotal_amount: string;
  can_checkout: boolean;
  priced_at: string;
};
export type CartBlocker = { code: CartBlockerCode; variant_id: number | null; message: string };
export type CartQuote = CartRead & { blockers: CartBlocker[]; delivery_fee_included: false };
export type CartRequest = (
  path: string,
  options?: { method?: string; body?: unknown }
) => Promise<unknown>;
/** Customer-owned cart transport and response validation.
 * The FastAPI backend alone prices, checks stock and decides checkout eligibility.
 * This module never calculates or submits currency totals or inventory values.
 */
export class CartContractError extends Error {
  constructor(message = 'The cart returned an unexpected response. Please refresh.') {
    super(message);
    this.name = 'CartContractError';
  }
}
function fail(message?: string): never {
  throw new CartContractError(message);
}
const decimal = (x: unknown): x is string =>
  typeof x === 'string' && /^\d{1,12}(?:\.\d{1,3})?$/.test(x) && Number.isFinite(Number(x));
const money = (x: unknown): x is string =>
  typeof x === 'string' && /^\d{1,12}(?:\.\d{1,2})?$/.test(x) && Number.isFinite(Number(x));
const availability = new Set(['available', 'insufficient_stock', 'out_of_stock', 'inactive']);
const blockerCodes = new Set([
  'empty_cart',
  'inactive_product',
  'out_of_stock',
  'insufficient_stock',
  'invalid_quantity',
  'unpriced_item',
]);

/** No binary floats, exponent notation, more than 3 fractional places, or zero quantity. */
export function normalizeCartQuantity(raw: string): string {
  if (typeof raw !== 'string') fail('Enter an exact numeric quantity.');
  const value = raw.trim();
  if (!/^\d{1,12}(?:\.\d{1,3})?$/.test(value)) {
    fail('Enter a positive quantity with up to three decimal places.');
  }
  const [integer, fraction = ''] = value.split('.');
  const whole = integer.replace(/^0+/, '') || '0';
  const decimals = fraction.replace(/0+$/, '');
  if ((whole === '0' && !Number(decimals)) || whole.length + decimals.length > 12) {
    fail('Enter a valid positive quantity within the supported range.');
  }
  return `${whole}${decimals ? `.${decimals}` : ''}`;
}
function checkedItem(line: unknown): CartLine {
  if (
    !isRecord(line) ||
    !isPositiveId(line.variant_id) ||
    !isPositiveId(line.product_id) ||
    !isNonemptyString(line.product_name) ||
    !isNonemptyString(line.variant_name) ||
    !isNonemptyString(line.unit_code) ||
    !isPositiveQuantity(line.quantity) ||
    line.currency !== 'BDT' ||
    !money(line.unit_price) ||
    !money(line.line_total) ||
    !decimal(line.available_quantity) ||
    !isMember(availability, line.availability)
  ) {
    fail();
  }
  return line as CartLine;
}
export function checkedCart(payload: unknown): CartRead {
  if (
    !isRecord(payload) ||
    (payload.cart_id !== null && !isPositiveId(payload.cart_id)) ||
    payload.status !== 'active' ||
    payload.currency !== 'BDT' ||
    !Array.isArray(payload.items) ||
    !money(payload.subtotal_amount) ||
    typeof payload.can_checkout !== 'boolean' ||
    !isTimestamp(payload.priced_at)
  ) {
    fail();
  }
  const ids = new Set();
  for (const item of payload.items) {
    checkedItem(item);
    if (ids.has(item.variant_id)) fail();
    ids.add(item.variant_id);
  }
  if (
    (payload.cart_id === null && payload.items.length > 0) ||
    (!payload.items.length && payload.can_checkout) ||
    (payload.can_checkout && payload.items.some(x => x.availability !== 'available'))
  ) {
    fail();
  }
  return payload as CartRead;
}
export function checkedQuote(payload: unknown): CartQuote {
  const cart = checkedCart(payload);
  const quote = payload as CartRead & { blockers?: unknown; delivery_fee_included?: unknown };
  if (
    !Array.isArray(quote.blockers) ||
    quote.delivery_fee_included !== false ||
    cart.can_checkout !== (quote.blockers.length === 0)
  ) {
    fail();
  }
  for (const blocker of quote.blockers) {
    if (
      !isRecord(blocker) ||
      !isMember(blockerCodes, blocker.code) ||
      !isNonemptyString(blocker.message) ||
      blocker.message.length > 180 ||
      (blocker.code === 'empty_cart'
        ? blocker.variant_id !== null
        : !isPositiveId(blocker.variant_id) ||
          !cart.items.some(x => x.variant_id === blocker.variant_id))
    ) {
      fail();
    }
  }
  if (
    cart.items.length === 0
      ? quote.blockers.length !== 1 || quote.blockers[0].code !== 'empty_cart'
      : quote.blockers.some(x => x.code === 'empty_cart')
  ) {
    fail();
  }
  return quote as CartQuote;
}
export function cartAvailabilityLabel(value: CartAvailability): string {
  switch (value) {
    case 'available':
      return 'Available';
    case 'insufficient_stock':
      return 'Not enough stock';
    case 'out_of_stock':
      return 'Out of stock';
    case 'inactive':
      return 'No longer available';
    default:
      return 'Availability unavailable';
  }
}
export function formatCartQuantity(value: string): string {
  if (!decimal(value)) return '—';
  return new Intl.NumberFormat('en-BD', { maximumFractionDigits: 3 }).format(Number(value));
}

export const CART_CHANGED_EVENT: string = 'smartstock:cart-changed';
function confirmedMutation(cart: CartRead) {
  if (typeof window !== 'undefined') window.dispatchEvent(new Event(CART_CHANGED_EVENT));
  return cart;
}

/** Takes the existing customer session's request(path, options); no public credentials. */
export function createCartClient(request: CartRequest): {
  getCart(): Promise<CartRead>;
  getQuote(): Promise<CartQuote>;
  setQuantity(variantId: number, quantity: string): Promise<CartRead>;
  remove(variantId: number): Promise<CartRead>;
  clear(): Promise<CartRead>;
} {
  if (typeof request !== 'function') {
    throw new TypeError('A customer session request function is required.');
  }
  const path = '/customers/me/cart';
  return Object.freeze({
    async getCart() {
      return checkedCart(await request(path));
    },
    async getQuote() {
      return checkedQuote(await request(`${path}/quote`));
    },
    async setQuantity(variantId: number, quantity: string) {
      if (!isPositiveId(variantId)) throw new TypeError('A valid product variant is required.');
      const exact = normalizeCartQuantity(quantity);
      return confirmedMutation(
        checkedCart(
          await request(`${path}/items/${variantId}`, { method: 'PUT', body: { quantity: exact } })
        )
      );
    },
    async remove(variantId: number) {
      if (!isPositiveId(variantId)) throw new TypeError('A valid product variant is required.');
      return confirmedMutation(
        checkedCart(await request(`${path}/items/${variantId}`, { method: 'DELETE' }))
      );
    },
    async clear() {
      return confirmedMutation(checkedCart(await request(`${path}/items`, { method: 'DELETE' })));
    },
  });
}

/** Single-tab serialization prevents concurrent add buttons overwriting each other's absolute PUTs.
 * This queue is tab-local; concurrent writes from other tabs still use the API's absolute quantities.
 */
let mutationTail: Promise<unknown> = Promise.resolve();
export function queueCartMutation<T>(work: () => Promise<T>): Promise<T> {
  if (typeof work !== 'function') throw new TypeError('Cart mutation must be a function.');
  const pending = mutationTail.then(work, work);
  mutationTail = pending.catch(() => {});
  return pending;
}

// Catalog administration allows fractions only for these units. A weight/volume
// unit alone never establishes that this particular variant permits fractions.
const fractionalUnits = new Set(['g', 'kg', 'ml', 'l']);
export function quantityRule(item: CartLine, variant?: CatalogVariant): boolean | null {
  if (variant?.id === item.variant_id && typeof variant.allow_fractional_quantity === 'boolean') {
    return variant.allow_fractional_quantity;
  }
  return fractionalUnits.has(item.unit_code) ? null : false;
}
export function validateQuantityDraft(
  raw: string,
  item: CartLine,
  fractional: boolean | null
): { quantity: string | null; error: string; changed: boolean } {
  try {
    const quantity = normalizeCartQuantity(raw);
    if (fractional === false && !Number.isInteger(Number(quantity))) {
      throw new Error('Enter a whole-number quantity.');
    }
    if (Number(quantity) > Number(item.available_quantity)) {
      throw new Error('Quantity exceeds the currently reported stock.');
    }
    return { quantity, error: '', changed: Number(quantity) !== Number(item.quantity) };
  } catch (error) {
    return {
      quantity: null,
      error: error instanceof Error ? error.message : 'Enter a valid quantity.',
      changed: false,
    };
  }
}
