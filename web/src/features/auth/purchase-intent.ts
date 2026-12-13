export type PurchaseIntent = {
  path: string;
  variantId: number;
  quantity: number;
  createdAt: number;
};
type Store = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;
import { safeCustomerReturnTo } from './safe-return.ts';
const KEY = 'smartstock:purchase-intent:v1';
const TTL = 30 * 60 * 1000;
export function validatePurchaseIntent(
  input: unknown,
  now: number = Date.now()
): PurchaseIntent | null {
  if (!input || typeof input !== 'object') return null;
  const raw = input as Partial<PurchaseIntent>;
  if (
    typeof raw.path !== 'string' ||
    !/^\/products\/[a-zA-Z0-9_-]{1,120}$/.test(raw.path) ||
    safeCustomerReturnTo(raw.path) !== raw.path ||
    typeof raw.variantId !== 'number' ||
    !Number.isSafeInteger(raw.variantId) ||
    raw.variantId <= 0 ||
    typeof raw.quantity !== 'number' ||
    !Number.isFinite(raw.quantity) ||
    raw.quantity <= 0 ||
    raw.quantity > 1e9 ||
    Math.abs(raw.quantity * 1000 - Math.round(raw.quantity * 1000)) > 1e-4 ||
    typeof raw.createdAt !== 'number' ||
    !Number.isFinite(raw.createdAt) ||
    raw.createdAt > now ||
    now - raw.createdAt > TTL
  ) {
    return null;
  }
  return {
    path: raw.path,
    variantId: raw.variantId,
    quantity: raw.quantity,
    createdAt: raw.createdAt,
  };
}
export function savePurchaseIntent(
  store: Store,
  path: string,
  variantId: number,
  quantity: number,
  now: number = Date.now()
): boolean {
  const intent = validatePurchaseIntent({ path, variantId, quantity, createdAt: now }, now);
  if (!intent) return false;
  try {
    store.setItem(KEY, JSON.stringify(intent));
    return true;
  } catch {
    return false;
  }
}
export function readPurchaseIntent(store: Store, now: number = Date.now()): PurchaseIntent | null {
  try {
    const raw = store.getItem(KEY);
    if (!raw) return null;
    const result = validatePurchaseIntent(JSON.parse(raw), now);
    if (!result) store.removeItem(KEY);
    return result;
  } catch {
    return null;
  }
}
export function takePurchaseIntent(
  store: Store,
  path: string,
  now: number = Date.now()
): PurchaseIntent | null {
  const intent = readPurchaseIntent(store, now);
  if (!intent || intent.path !== path) return null;
  try {
    store.removeItem(KEY);
  } catch {
    return null;
  }
  return intent;
}
export function authJourneyHref(
  route: '/login' | '/register' | '/verify-email',
  next: unknown
): string {
  if (!['/login', '/register', '/verify-email'].includes(route)) {
    throw new Error('Unsupported authentication route');
  }
  const safe = safeCustomerReturnTo(next);
  return safe === '/' ? route : `${route}?next=${encodeURIComponent(safe)}`;
}
