import {
  isRecord,
  isArray,
  isPositiveId,
  isPage,
  isIdempotencyKey,
  type Page,
  isPositiveQuantity,
  isString,
  isNonemptyString,
  isNullableString,
  isTimestamp,
} from '../../lib/wire-validation.ts';
import type { CartQuote } from '../cart/cart-client.ts';
import { checkedQuote } from '../cart/cart-client.ts';

export type Address = {
  id: number;
  label: string | null;
  recipient_name: string;
  phone: string;
  address_line1: string;
  address_line2: string | null;
  area: string | null;
  city: string;
  postal_code: string | null;
  delivery_instructions: string | null;
  is_default: boolean;
  created_at: string;
  updated_at: string;
};
export type AddressDraft = {
  label: string | null;
  recipient_name: string;
  phone: string;
  address_line1: string;
  address_line2: string | null;
  area: string | null;
  city: string;
  postal_code: string | null;
  delivery_instructions: string | null;
  is_default?: boolean;
};
export type Serviceability = {
  serviceable: boolean;
  reason: string;
  delivery_zone: { id: number; code: string; name: string } | null;
};
export type DeliveryQuote = {
  address_id: number;
  serviceable: boolean;
  reason: string;
  delivery_zone: { id: number; code: string; name: string } | null;
  currency: 'BDT';
  subtotal_amount: string;
  delivery_fee: string | null;
  total_amount: string | null;
  minimum_order_amount: string | null;
  free_delivery_threshold: string | null;
  free_delivery_applied: boolean;
  meets_minimum_order: boolean;
  can_checkout: boolean;
  blockers: { code: string; message: string; variant_id: number | null }[];
  priced_at: string;
};
export type Receipt = {
  order_id: number;
  order_number: string;
  status: string;
  payment_method: 'cod';
  payment_status: string;
  currency: 'BDT';
  address_id: number | null;
  delivery_zone_id: number | null;
  subtotal_amount: string;
  delivery_fee: string;
  total_amount: string;
  items: {
    product_name: string;
    variant_name: string | null;
    sku: string | null;
    quantity: string;
    unit_code: string;
    unit_price: string;
    line_total: string;
  }[];
  created_at: string;
  replayed: boolean;
};
export type RecentOrder = {
  id: number;
  order_number: string;
  status: string;
  total_amount: string;
  currency: 'BDT';
  created_at: string;
  items: { product_name: string; quantity: string }[];
};
type RecentOrderPage = { data: RecentOrder[] };
type DraftLocation = {
  city: string;
  area: string | null;
  postal_code: string | null;
};
type CheckoutClientContract = {
  listAddresses(): Promise<Address[]>;
  createAddress(payload: AddressDraft): Promise<Address>;
  updateAddress(id: number, payload: AddressDraft): Promise<Address>;
  deleteAddress(id: number): Promise<void>;
  makeDefault(id: number): Promise<Address>;
  checkDraft(payload: {
    city: string;
    area: string | null;
    postal_code: string | null;
  }): Promise<Serviceability>;
  checkSaved(id: number): Promise<Serviceability>;
  cartQuote(): Promise<CartQuote>;
  deliveryQuote(id: number): Promise<DeliveryQuote>;
  checkout(id: number, note: string, key: string): Promise<Receipt>;
  recentOrders(): Promise<RecentOrder[]>;
};

// Validate customer-owned addresses and cash-on-delivery checkout responses.
// FastAPI remains authoritative for account ownership, stock, price, delivery and idempotency.
export class CheckoutContractError extends Error {
  constructor(message: string = 'The server returned an unexpected address or checkout response.') {
    super(message);
    this.name = 'CheckoutContractError';
  }
}
function fail(message?: string): never {
  throw new CheckoutContractError(message);
}
const parseableDate = (value: unknown) => isString(value) && Number.isFinite(Date.parse(value));
const money = (value: unknown) =>
  isString(value) && /^(?:0|[1-9]\d{0,9})(?:\.\d{1,2})?$/.test(value);
const id = (value: unknown) => {
  if (!isPositiveId(value)) throw new TypeError('Choose a valid saved address.');
  return value;
};
const blocker = (value: unknown) =>
  isRecord(value) &&
  isNonemptyString(value.code) &&
  isNonemptyString(value.message) &&
  (value.variant_id === null || isPositiveId(value.variant_id));
const zone = (value: unknown) =>
  isRecord(value) &&
  isPositiveId(value.id) &&
  isNonemptyString(value.code) &&
  isNonemptyString(value.name);
export function checkedAddress(raw: unknown): Address {
  if (
    !isRecord(raw) ||
    !isPositiveId(raw.id) ||
    !isNullableString(raw.label) ||
    !isNonemptyString(raw.recipient_name) ||
    !isNonemptyString(raw.phone) ||
    !isNonemptyString(raw.address_line1) ||
    !isNullableString(raw.address_line2) ||
    !isNullableString(raw.area) ||
    !isNonemptyString(raw.city) ||
    !isNullableString(raw.postal_code) ||
    !isNullableString(raw.delivery_instructions) ||
    typeof raw.is_default !== 'boolean' ||
    !parseableDate(raw.created_at) ||
    !parseableDate(raw.updated_at)
  ) {
    fail();
  }
  return raw as Address;
}
export function checkedAddressPage(raw: unknown): Page<Address> {
  if (!isPage(raw) || (raw.pagination.page !== 1 && !raw.pagination.has_previous)) fail();
  const seen = new Set();
  for (const item of raw.data) {
    const validated = checkedAddress(item);
    if (seen.has(validated.id)) fail();
    seen.add(validated.id);
  }
  return raw as Page<Address>;
}
export function checkedAddressDetail(raw: unknown): Address {
  if (!isRecord(raw)) fail();
  return checkedAddress(raw.data);
}
export function checkedServiceability(raw: unknown): Serviceability {
  if (!isRecord(raw)) fail();
  const d = raw.data;
  if (
    !isRecord(d) ||
    typeof d.serviceable !== 'boolean' ||
    !isString(d.reason) ||
    (d.delivery_zone !== null && !zone(d.delivery_zone)) ||
    (d.serviceable && !d.delivery_zone) ||
    (!d.serviceable && d.delivery_zone !== null)
  ) {
    fail();
  }
  return d as Serviceability;
}
export function checkedDeliveryQuote(raw: unknown): DeliveryQuote {
  if (
    !isRecord(raw) ||
    !isPositiveId(raw.address_id) ||
    typeof raw.serviceable !== 'boolean' ||
    !isString(raw.reason) ||
    raw.currency !== 'BDT' ||
    !money(raw.subtotal_amount) ||
    !(raw.delivery_zone === null || zone(raw.delivery_zone)) ||
    ![
      raw.delivery_fee,
      raw.total_amount,
      raw.minimum_order_amount,
      raw.free_delivery_threshold,
    ].every(value => value === null || money(value)) ||
    typeof raw.free_delivery_applied !== 'boolean' ||
    typeof raw.meets_minimum_order !== 'boolean' ||
    typeof raw.can_checkout !== 'boolean' ||
    !isArray(raw.blockers) ||
    !raw.blockers.every(blocker) ||
    !isTimestamp(raw.priced_at)
  ) {
    fail();
  }
  if (
    raw.serviceable
      ? !raw.delivery_zone || raw.delivery_fee === null || raw.total_amount === null
      : raw.delivery_zone !== null ||
        raw.delivery_fee !== null ||
        raw.total_amount !== null ||
        raw.can_checkout
  ) {
    fail();
  }
  if (raw.can_checkout && (!raw.serviceable || !raw.meets_minimum_order || raw.blockers.length)) {
    fail();
  }
  return raw as DeliveryQuote;
}
export function checkedReceipt(raw: unknown): Receipt {
  if (
    !isRecord(raw) ||
    !isPositiveId(raw.order_id) ||
    !isNonemptyString(raw.order_number) ||
    !isNonemptyString(raw.status) ||
    raw.payment_method !== 'cod' ||
    !isNonemptyString(raw.payment_status) ||
    raw.currency !== 'BDT' ||
    !(raw.address_id === null || isPositiveId(raw.address_id)) ||
    !(raw.delivery_zone_id === null || isPositiveId(raw.delivery_zone_id)) ||
    !money(raw.subtotal_amount) ||
    !money(raw.delivery_fee) ||
    !money(raw.total_amount) ||
    !isArray(raw.items) ||
    !raw.items.length ||
    !parseableDate(raw.created_at) ||
    typeof raw.replayed !== 'boolean'
  ) {
    fail();
  }
  for (const item of raw.items) {
    if (
      !isRecord(item) ||
      !isNonemptyString(item.product_name) ||
      !isNullableString(item.variant_name) ||
      !isNullableString(item.sku) ||
      !isPositiveQuantity(item.quantity) ||
      !isNonemptyString(item.unit_code) ||
      !money(item.unit_price) ||
      !money(item.line_total)
    ) {
      fail();
    }
  }
  return raw as Receipt;
}
export function checkedOrderPage(raw: unknown): RecentOrderPage {
  if (!isRecord(raw) || !isArray(raw.data) || !isRecord(raw.pagination)) fail();
  for (const order of raw.data) {
    if (
      !isRecord(order) ||
      !isPositiveId(order.id) ||
      !isNonemptyString(order.order_number) ||
      !isNonemptyString(order.status) ||
      !money(order.total_amount) ||
      order.currency !== 'BDT' ||
      !parseableDate(order.created_at) ||
      !isArray(order.items)
    ) {
      fail();
    }
    for (const item of order.items) {
      if (
        !isRecord(item) ||
        !isNonemptyString(item.product_name) ||
        !isPositiveQuantity(item.quantity)
      ) {
        fail();
      }
    }
  }
  return raw as RecentOrderPage;
}
const optionalFields: (keyof Omit<AddressDraft, 'is_default'>)[] = [
  'label',
  'address_line2',
  'area',
  'postal_code',
  'delivery_instructions',
];
const requiredFields: (keyof Omit<AddressDraft, 'is_default'>)[] = [
  'recipient_name',
  'phone',
  'address_line1',
  'city',
];
const limits = {
  label: 60,
  recipient_name: 150,
  phone: 30,
  address_line1: 255,
  address_line2: 255,
  area: 120,
  city: 100,
  postal_code: 20,
  delivery_instructions: 1000,
};
export function checkedAddressInput(
  raw: Partial<AddressDraft>,
  { create = false }: { create?: boolean } = {}
): AddressDraft {
  if (!isRecord(raw)) throw new TypeError('Address form is invalid.');
  const fields = [...requiredFields, ...optionalFields];
  const allowed = new Set([...fields, ...(create ? ['is_default'] : [])]);
  if (Object.keys(raw).some(key => !allowed.has(key))) fail('Unexpected address field.');
  const output: Record<string, string | boolean | null> = {};
  for (const key of fields) {
    if (!(key in raw)) {
      if (create && requiredFields.includes(key)) fail(`Enter ${key.replaceAll('_', ' ')}.`);
      continue;
    }
    const value = raw[key];
    if (typeof value !== 'string' && value !== null) fail('Address fields must contain text.');
    const normalized =
      key === 'delivery_instructions'
        ? value?.trim() || ''
        : (value || '').trim().replace(/\s+/g, ' ');
    if (normalized.length > limits[key]) fail(`${key.replaceAll('_', ' ')} is too long.`);
    if (
      key === 'delivery_instructions'
        ? /[\x00-\x08\x0b\x0c\x0e-\x1f]/.test(normalized)
        : /[\x00-\x1f\x7f]/.test(normalized)
    ) {
      fail('Address contains invalid characters.');
    }
    if (requiredFields.includes(key) && !normalized) fail(`Enter ${key.replaceAll('_', ' ')}.`);
    output[key] = normalized || null;
  }
  if (typeof output.phone === 'string' && output.phone) {
    if (!/^\+?[0-9][0-9\s().-]*$/.test(output.phone)) fail('Enter a valid phone number.');
    const digits = output.phone.replace(/\D/g, '');
    if (digits.length < 7 || digits.length > 15) fail('Phone must contain 7–15 digits.');
    output.phone = (output.phone.startsWith('+') ? '+' : '') + digits;
  }
  if (
    typeof output.postal_code === 'string' &&
    output.postal_code &&
    !/^[A-Za-z0-9][A-Za-z0-9 -]{0,19}$/.test(output.postal_code)
  ) {
    fail('Invalid postal code.');
  }
  if (create) {
    if (typeof raw.is_default !== 'boolean') fail('Default selection must be explicit.');
    output.is_default = raw.is_default as boolean;
  } else if (!Object.keys(output).length) {
    fail('Provide an address field to edit.');
  }
  return output as unknown as AddressDraft;
}
export function checkedDraftLocation(raw: {
  city: string;
  area: string | null;
  postal_code: string | null;
}): DraftLocation {
  if (!isRecord(raw) || Object.keys(raw).some(k => !['city', 'area', 'postal_code'].includes(k))) {
    fail();
  }
  const value = checkedAddressInput({
    city: raw.city,
    area: raw.area ?? null,
    postal_code: raw.postal_code ?? null,
  });
  return { city: value.city, area: value.area, postal_code: value.postal_code };
}
export function checkedNote(raw: string): string | null {
  if (!isString(raw)) fail('Delivery note must be text.');
  if (raw.length > 1000 || /[\x00-\x08\x0b\x0c\x0e-\x1f]/.test(raw)) {
    fail('Delivery note must be at most 1000 characters.');
  }
  return raw.trim() || null;
}
export function createCheckoutClient(
  request: (
    path: string,
    options?: { method?: string; body?: unknown; headers?: { 'Idempotency-Key': string } }
  ) => Promise<unknown>
): CheckoutClientContract {
  if (typeof request !== 'function') {
    throw new TypeError('Authenticated customer request required.');
  }
  const addressBase = '/customers/me/addresses';
  return Object.freeze<CheckoutClientContract>({
    async listAddresses() {
      const items = [];
      const seen = new Set();
      for (let page = 1; page <= 100; page++) {
        const response = checkedAddressPage(
          await request(`${addressBase}?page=${page}&page_size=100`)
        );
        if (response.pagination.page !== page) fail('Address pagination is inconsistent.');
        for (const address of response.data) {
          if (seen.has(address.id)) fail();
          seen.add(address.id);
          items.push(address);
        }
        if (!response.pagination.has_next) return items;
      }
      return fail('Too many address pages to load safely.');
    },
    async createAddress(payload) {
      return checkedAddressDetail(
        await request(addressBase, {
          method: 'POST',
          body: checkedAddressInput(payload, { create: true }),
        })
      );
    },
    async updateAddress(addressId, payload) {
      return checkedAddressDetail(
        await request(`${addressBase}/${id(addressId)}`, {
          method: 'PATCH',
          body: checkedAddressInput(payload),
        })
      );
    },
    async deleteAddress(addressId) {
      return request(`${addressBase}/${id(addressId)}`, { method: 'DELETE' }) as Promise<void>;
    },
    async makeDefault(addressId) {
      return checkedAddressDetail(
        await request(`${addressBase}/${id(addressId)}/default`, { method: 'PUT' })
      );
    },
    async checkDraft(payload) {
      return checkedServiceability(
        await request(`${addressBase}/serviceability`, {
          method: 'POST',
          body: checkedDraftLocation(payload),
        })
      );
    },
    async checkSaved(addressId) {
      return checkedServiceability(await request(`${addressBase}/${id(addressId)}/serviceability`));
    },
    async cartQuote() {
      return checkedQuote(await request('/customers/me/cart/quote'));
    },
    async deliveryQuote(addressId) {
      const result = checkedDeliveryQuote(
        await request(`/customers/me/cart/delivery-quote?address_id=${id(addressId)}`)
      );
      if (result.address_id !== addressId) fail('Delivery quote address mismatch.');
      return result;
    },
    async checkout(addressId, note, key) {
      id(addressId);
      const normalized = checkedNote(note);
      if (!isIdempotencyKey(key)) throw new TypeError('Invalid checkout idempotency key.');
      const result = checkedReceipt(
        await request('/customers/me/checkout', {
          method: 'POST',
          headers: { 'Idempotency-Key': key },
          body: { address_id: addressId, customer_note: normalized },
        })
      );
      if (result.address_id !== addressId) fail('Checkout receipt address mismatch.');
      return result;
    },
    async recentOrders() {
      return checkedOrderPage(await request('/customers/me/orders?page=1&page_size=20')).data;
    },
  });
}
export function quoteSignature(
  cart: CartQuote | null,
  delivery: DeliveryQuote | null
): string | null {
  if (!cart || !delivery) return null;
  return JSON.stringify({
    cart_id: cart.cart_id,
    items: cart.items
      .map((item): [number, string, string, string, string, string] => [
        item.variant_id,
        item.quantity,
        item.unit_price,
        item.line_total,
        item.availability,
        item.available_quantity,
      ])
      .sort((a, b) => a[0] - b[0]),
    subtotal_amount: cart.subtotal_amount,
    address_id: delivery.address_id,
    zone_id: delivery.delivery_zone?.id ?? null,
    delivery_fee: delivery.delivery_fee,
    total_amount: delivery.total_amount,
    can_checkout: cart.can_checkout && delivery.can_checkout,
  });
}

/** Presentation only; checkout readiness and totals remain server-authoritative. */
export function quotePresentation({
  busy,
  error,
  cart,
  delivery,
  selectedId,
}: {
  busy: boolean;
  error: string;
  cart: CartQuote | null;
  delivery: DeliveryQuote | null;
  selectedId: number | null;
}):
  | 'Updating'
  | 'Loading'
  | 'Stale'
  | 'Unavailable'
  | 'Select address'
  | 'Inconsistent'
  | 'Current' {
  if (busy) return cart && delivery && delivery.address_id === selectedId ? 'Updating' : 'Loading';
  if (error) {
    return cart && delivery && delivery.address_id === selectedId ? 'Stale' : 'Unavailable';
  }
  if (!selectedId) return 'Select address';
  if (!cart || !delivery) return 'Unavailable';
  if (!quoteAlignedFor(cart, delivery, selectedId)) return 'Inconsistent';
  return 'Current';
}

export type QuoteState = {
  addressId: number | null;
  cart: CartQuote | null;
  delivery: DeliveryQuote | null;
  busy: boolean;
  error: string;
};
export const emptyQuote: QuoteState = {
  addressId: null,
  cart: null,
  delivery: null,
  busy: false,
  error: '',
};
export function beginQuote(
  previous: QuoteState,
  addressId: number | null,
  force = false
): QuoteState {
  return {
    ...(force || previous.addressId !== addressId ? emptyQuote : previous),
    addressId,
    busy: true,
    error: '',
  };
}
export function finishQuote(
  addressId: number | null,
  cart: CartQuote,
  delivery: DeliveryQuote | null
): QuoteState {
  return { addressId, cart, delivery, busy: false, error: '' };
}
export function quoteAlignedFor(
  cart: CartQuote | null,
  delivery: DeliveryQuote | null,
  addressId: number | null
): boolean {
  return Boolean(
    cart &&
      delivery &&
      delivery.address_id === addressId &&
      cart.subtotal_amount === delivery.subtotal_amount
  );
}
export function checkoutQuoteMatches(
  cart: CartQuote,
  delivery: DeliveryQuote,
  latestCart: CartQuote,
  latestDelivery: DeliveryQuote,
  addressId: number
): boolean {
  return (
    quoteAlignedFor(latestCart, latestDelivery, addressId) &&
    latestCart.can_checkout &&
    latestDelivery.can_checkout &&
    quoteSignature(cart, delivery) === quoteSignature(latestCart, latestDelivery)
  );
}

export type CheckoutAttempt = {
  userId: number;
  addressId: number;
  note: string;
  key: string;
  signature: string;
  startedAt: number;
};
export type CorruptCheckoutAttempt = { corrupt: true };
export type AttemptStore = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;
// Checkout attempt metadata belongs to one customer in one browser tab; it contains no auth token.
// Pending keys survive reload to prevent accidental duplicate COD submissions.
const PREFIX = 'smartstock:n06:checkout:';
export function freshCheckoutKey(
  cryptoProvider: Pick<Crypto, 'randomUUID' | 'getRandomValues'> = globalThis.crypto
): string {
  if (typeof cryptoProvider?.randomUUID === 'function') {
    return `eshop-${cryptoProvider.randomUUID()}`;
  }
  if (typeof cryptoProvider?.getRandomValues === 'function') {
    const bytes = new Uint8Array(16);
    cryptoProvider.getRandomValues(bytes);
    return `eshop-${Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('')}`;
  }
  throw new Error('Checkout needs a secure browser context (HTTPS or localhost).');
}
export function checkedAttempt(input: unknown): CheckoutAttempt {
  if (!input || typeof input !== 'object') throw new Error('Stored checkout attempt is invalid.');
  const attempt = input as Partial<CheckoutAttempt>;
  if (
    !isPositiveId(attempt.userId) ||
    !isPositiveId(attempt.addressId) ||
    typeof attempt.note !== 'string' ||
    attempt.note.length > 1000 ||
    !isIdempotencyKey(attempt.key) ||
    typeof attempt.signature !== 'string' ||
    !attempt.signature ||
    typeof attempt.startedAt !== 'number' ||
    !Number.isFinite(attempt.startedAt) ||
    attempt.startedAt <= 0
  ) {
    throw new Error('Stored checkout attempt is invalid.');
  }
  return attempt as CheckoutAttempt;
}
export function newAttempt(
  userId: number,
  addressId: number,
  note: string,
  signature: string,
  generate: () => string = freshCheckoutKey
): CheckoutAttempt {
  return checkedAttempt({
    userId,
    addressId,
    note,
    key: generate(),
    signature,
    startedAt: Date.now(),
  });
}
function storageKey(userId: number) {
  if (!isPositiveId(userId)) throw new TypeError('A verified customer ID is required.');
  return `${PREFIX}${userId}`;
}
export function readPendingAttempt(
  store: AttemptStore | null,
  userId: number
): CheckoutAttempt | CorruptCheckoutAttempt | null {
  if (!store) return null;
  const raw = store.getItem(storageKey(userId));
  if (!raw) return null;
  try {
    const parsed = checkedAttempt(JSON.parse(raw));
    return parsed.userId === userId ? parsed : null;
  } catch {
    return { corrupt: true };
  } // Fail closed: never mint a fresh key over unreadable pending metadata.
}
export function writePendingAttempt(store: AttemptStore, attempt: CheckoutAttempt): void {
  checkedAttempt(attempt);
  store.setItem(storageKey(attempt.userId), JSON.stringify(attempt));
}
export function clearPendingAttempt(store: AttemptStore | null, userId: number): void {
  store?.removeItem(storageKey(userId));
}

/** A delayed completion must never remove a different outstanding attempt. */
export function clearCompletedAttempt(store: AttemptStore | null, attempt: CheckoutAttempt): void {
  const saved = readPendingAttempt(store, attempt.userId);
  if (saved && 'key' in saved && saved.key === attempt.key) {
    clearPendingAttempt(store, attempt.userId);
  }
}
