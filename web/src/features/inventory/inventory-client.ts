import {
  isRecord,
  isArray,
  isPositiveId,
  isPage,
  isIdempotencyKey,
  type Page,
  isNullableString,
  isTimestamp,
  readData,
} from '../../lib/wire-validation.ts';
export type InventoryPage<T> = Page<T>;
export type InventoryBatch = {
  id: number;
  variant_id: number;
  batch_code: string | null;
  received_quantity: string;
  remaining_quantity: string;
  received_at: string;
  expiry_date: string | null;
  status: string;
  supplier_reference: string | null;
  created_at: string;
};
export type InventoryAvailability = {
  variant_id: number;
  available_quantity: string;
  quarantined_quantity: string;
  expired_unreconciled_quantity: string;
  next_expiry_date: string | null;
};
export type InventoryMovement = {
  id: number;
  variant_id: number;
  batch_id: number;
  movement_type: string;
  quantity_delta: string;
  quantity_after: string;
  reason: string | null;
  order_id: number | null;
  actor_user_id: number | null;
  created_at: string;
};
export type InventoryAlert = {
  kind: string;
  variant_id: number;
  batch_id: number | null;
  quantity: string;
  expiry_date: string | null;
  reorder_level: string | null;
};
export type InventoryReconciliation = {
  batch_id: number;
  variant_id: number;
  status: string;
  expiry_date: string | null;
  remaining_quantity: string;
  last_quantity_after: string | null;
  reserved_quantity: string;
  stale_reserved_quantity: string;
  issues: string[];
};
export type StockReceiptForm = {
  quantity: string;
  batch_code: string;
  expiry_date: string;
  supplier_reference: string;
  status: string;
};
export type StockAdjustmentForm = { movement_type: string; quantity: string; reason: string };
export type BatchStatusForm = { status: string; reason: string };
export type StockAttempt = {
  kind: 'receipt' | 'adjustment';
  userId: number;
  entityId: number;
  payload: Record<string, unknown>;
  key: string;
  startedAt: number;
};
export type PendingStock = StockAttempt | { corrupt: true } | null;
export type StockStore = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;
type InventoryClientContract = {
  availability(id: number): Promise<InventoryAvailability>;
  batches(id: number, filters?: Record<string, unknown>): Promise<InventoryPage<InventoryBatch>>;
  batch(id: number): Promise<InventoryBatch>;
  movements(filters?: Record<string, unknown>): Promise<InventoryPage<InventoryMovement>>;
  alerts(filters?: Record<string, unknown>): Promise<InventoryPage<InventoryAlert>>;
  reconciliation(
    filters?: Record<string, unknown>
  ): Promise<InventoryPage<InventoryReconciliation>>;
  receive(
    id: number,
    form: StockReceiptForm,
    key: string
  ): Promise<{ batch: InventoryBatch; movement: InventoryMovement; replayed: boolean }>;
  adjust(
    id: number,
    form: StockAdjustmentForm,
    key: string
  ): Promise<{ batch: InventoryBatch; movement: InventoryMovement; replayed: boolean }>;
  setStatus(
    id: number,
    form: BatchStatusForm
  ): Promise<{ batch: InventoryBatch; changed: boolean }>;
};
// Inventory changes use the existing API; FastAPI owns stock calculations.
// All quantities are decimal strings; the browser NEVER computes or updates balances.
export const INVENTORY_PERMISSIONS: Readonly<{
  read: string;
  receive: string;
  adjust: string;
  ledger: string;
}> = Object.freeze({
  read: 'inventory.read',
  receive: 'inventory.batches.manage',
  adjust: 'inventory.adjust',
  ledger: 'inventory.ledger.read',
});
export const BATCH_STATUSES: readonly string[] = Object.freeze([
  'available',
  'quarantined',
  'expired',
  'closed',
]);
export const ADJUSTMENT_TYPES: readonly string[] = Object.freeze([
  'adjustment_in',
  'adjustment_out',
  'damage',
  'expiry_writeoff',
]);
export const ALERT_TYPES: readonly string[] = Object.freeze([
  'low_stock',
  'expiring',
  'expired',
  'quarantined',
]);
export const MOVEMENT_TYPES: readonly string[] = Object.freeze([
  'opening_balance',
  'receipt',
  'sale',
  'adjustment_in',
  'adjustment_out',
  'cancellation_return',
  'return_received',
  'damage',
  'expiry_writeoff',
]);
export class InventoryError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'InventoryError';
  }
}
const decimalPattern = /^(?:0|[1-9]\d*)(?:\.(\d+))?$/;
const datePattern = /^\d{4}-\d{2}-\d{2}$/;
const has = (values: readonly string[], value: unknown): value is string =>
  typeof value === 'string' && values.includes(value);
export function inventoryId(value: unknown): number {
  if (typeof value !== 'number' && !(typeof value === 'string' && /^[1-9]\d*$/.test(value))) {
    throw new InventoryError('Use a positive whole-number ID.');
  }
  const result = Number(value);
  if (!Number.isSafeInteger(result) || result <= 0) {
    throw new InventoryError('Use a valid positive ID.');
  }
  return result;
}
export function optionalInventoryId(value: unknown): number | null {
  return String(value ?? '').trim() ? inventoryId(value) : null;
}
export function stockDecimal(
  value: unknown,
  { positive = true }: { positive?: boolean } = {}
): string {
  const input = String(value ?? '').trim();
  const match = decimalPattern.exec(input);
  if (!match || match[1]?.length > 3) {
    throw new InventoryError(
      'Quantity must be a nonnegative decimal with at most 3 decimal places.'
    );
  }
  const [whole, fraction = ''] = input.split('.');
  if (whole.replace(/^0+(?=\d)/, '').length + fraction.length > 12) {
    throw new InventoryError('Quantity cannot exceed 12 digits.');
  }
  if (positive && !/[1-9]/.test(whole + fraction)) {
    throw new InventoryError('Quantity must be greater than zero.');
  }
  return input;
}
function isoDate(value: unknown) {
  if (typeof value !== 'string' || !datePattern.test(value)) {
    throw new InventoryError('Use an ISO date (YYYY-MM-DD).');
  }
  const parsed = new Date(`${value}T00:00:00Z`);
  if (!Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== value) {
    throw new InventoryError('Invalid calendar date.');
  }
  return value;
}
function optionalDate(value: unknown) {
  const s = String(value ?? '').trim();
  return s ? isoDate(s) : null;
}
function note(value: unknown, { max = 500, min = 3 } = {}) {
  const normalized = String(value ?? '')
    .trim()
    .replace(/\s+/g, ' ');
  if (normalized.length < min || normalized.length > max) {
    throw new InventoryError(`Reason must be ${min}–${max} characters.`);
  }
  return normalized;
}
export function receiptPayload(
  form: StockReceiptForm | Record<string, unknown>
): Record<string, unknown> {
  const code = String(form.batch_code ?? '')
    .trim()
    .toUpperCase();
  if (code && (code.length > 100 || !/^\w[\w.-]*$/.test(code) || !/^[A-Z0-9]/.test(code))) {
    throw new InventoryError('Batch code may contain only A–Z, 0–9, dot, underscore or hyphen.');
  }
  const supplier = String(form.supplier_reference ?? '')
    .trim()
    .replace(/\s+/g, ' ');
  if (supplier.length > 150) {
    throw new InventoryError('Supplier reference must be 150 characters or fewer.');
  }
  if (!has(['available', 'quarantined'], form.status)) {
    throw new InventoryError('Invalid initial batch status.');
  }
  return {
    quantity: stockDecimal(form.quantity),
    batch_code: code || null,
    expiry_date: optionalDate(form.expiry_date),
    supplier_reference: supplier || null,
    status: form.status,
  };
}
export function adjustmentPayload(
  form: StockAdjustmentForm | Record<string, unknown>
): Record<string, unknown> {
  if (!has(ADJUSTMENT_TYPES, form.movement_type)) {
    throw new InventoryError('Invalid stock adjustment type.');
  }
  return {
    movement_type: form.movement_type,
    quantity: stockDecimal(form.quantity),
    reason: note(form.reason),
  };
}
export function batchStatusPayload(form: BatchStatusForm): Record<string, unknown> {
  if (!has(BATCH_STATUSES, form.status)) throw new InventoryError('Invalid batch status.');
  return { status: form.status, reason: note(form.reason) };
}
function pageNumber(value: unknown, min: number, max: number, name: string) {
  const x = Number(value);
  if (!Number.isSafeInteger(x) || x < min || x > max) throw new InventoryError(`Invalid ${name}.`);
  return x;
}
export function inventoryQuery(
  filters: Record<string, unknown> = {},
  kind: 'batches' | 'movements' | 'alerts' | 'reconciliation' = 'batches'
): string {
  if (!has(['batches', 'movements', 'alerts', 'reconciliation'], kind)) {
    throw new InventoryError('Invalid inventory report.');
  }
  const params = new URLSearchParams();
  params.set('page', String(pageNumber(filters.page ?? 1, 1, 100000, 'page')));
  params.set('per_page', String(pageNumber(filters.per_page ?? 20, 1, 100, 'page size')));
  if (kind === 'batches') {
    if (filters.status) {
      if (!has(BATCH_STATUSES, filters.status)) {
        throw new InventoryError('Invalid batch status filter.');
      }
      params.set('status', filters.status);
    }
    if (filters.expiring_before) params.set('expiring_before', isoDate(filters.expiring_before));
  }
  if (kind === 'alerts') {
    params.set('days_ahead', String(pageNumber(filters.days_ahead ?? 30, 0, 365, 'alert horizon')));
    if (filters.kind) {
      if (!has(ALERT_TYPES, filters.kind)) throw new InventoryError('Invalid alert kind.');
      params.set('kind', filters.kind);
    }
  }
  if (kind === 'movements') {
    if (filters.movement_type) {
      if (!has(MOVEMENT_TYPES, filters.movement_type)) {
        throw new InventoryError('Invalid movement kind.');
      }
      params.set('movement_type', filters.movement_type);
    }
    if (filters.from_date) params.set('from_date', isoDate(filters.from_date));
    if (filters.to_date) params.set('to_date', isoDate(filters.to_date));
    const from = params.get('from_date');
    const to = params.get('to_date');
    if (from && to && from > to) throw new InventoryError('From date cannot be after to date.');
  }
  if (kind !== 'batches') {
    for (const key of kind === 'movements' ? ['variant_id', 'batch_id'] : ['variant_id']) {
      const val = optionalInventoryId(filters[key]);
      if (val !== null) params.set(key, String(val));
    }
  }
  return params.toString();
}
function invalid(): never {
  throw new InventoryError('Unexpected inventory API response.');
}
function quantity(value: unknown, signed = false): boolean {
  return (
    typeof value === 'string' &&
    (signed ? /^-?\d+(?:\.\d{1,3})?$/ : /^\d+(?:\.\d{1,3})?$/).test(value) &&
    Number.isFinite(Number(value))
  );
}
function dateOrNull(value: unknown): boolean {
  if (value === null) return true;
  try {
    isoDate(value);
    return true;
  } catch {
    return false;
  }
}
function optionalId(value: unknown): boolean {
  return value === null || isPositiveId(value);
}
function batchRecord(x: unknown): InventoryBatch {
  if (
    !isRecord(x) ||
    !isPositiveId(x.id) ||
    !isPositiveId(x.variant_id) ||
    !isNullableString(x.batch_code) ||
    !quantity(x.received_quantity) ||
    Number(x.received_quantity) <= 0 ||
    !quantity(x.remaining_quantity) ||
    !dateOrNull(x.expiry_date) ||
    !has(BATCH_STATUSES, x.status) ||
    !isTimestamp(x.received_at) ||
    !isTimestamp(x.created_at) ||
    !isNullableString(x.supplier_reference)
  ) {
    invalid();
  }
  return x as InventoryBatch;
}
function movementRecord(x: unknown): InventoryMovement {
  if (
    !isRecord(x) ||
    !isPositiveId(x.id) ||
    !isPositiveId(x.batch_id) ||
    !isPositiveId(x.variant_id) ||
    !has(MOVEMENT_TYPES, x.movement_type) ||
    !quantity(x.quantity_delta, true) ||
    Number(x.quantity_delta) === 0 ||
    !quantity(x.quantity_after) ||
    !isNullableString(x.reason) ||
    !optionalId(x.order_id) ||
    !optionalId(x.actor_user_id) ||
    !isTimestamp(x.created_at)
  ) {
    invalid();
  }
  return x as InventoryMovement;
}
function availabilityRecord(x: unknown): InventoryAvailability {
  if (
    !isRecord(x) ||
    !isPositiveId(x.variant_id) ||
    !quantity(x.available_quantity) ||
    !quantity(x.quarantined_quantity) ||
    !quantity(x.expired_unreconciled_quantity) ||
    !dateOrNull(x.next_expiry_date)
  ) {
    invalid();
  }
  return x as InventoryAvailability;
}
function alertRecord(x: unknown): InventoryAlert {
  if (
    !isRecord(x) ||
    !has(ALERT_TYPES, x.kind) ||
    !isPositiveId(x.variant_id) ||
    !optionalId(x.batch_id) ||
    !quantity(x.quantity) ||
    !dateOrNull(x.expiry_date) ||
    !(x.reorder_level === null || quantity(x.reorder_level))
  ) {
    invalid();
  }
  return x as InventoryAlert;
}
function reconciliationRecord(x: unknown): InventoryReconciliation {
  if (
    !isRecord(x) ||
    !isPositiveId(x.batch_id) ||
    !isPositiveId(x.variant_id) ||
    typeof x.status !== 'string' ||
    !dateOrNull(x.expiry_date) ||
    !quantity(x.remaining_quantity) ||
    !(x.last_quantity_after === null || quantity(x.last_quantity_after)) ||
    !quantity(x.reserved_quantity) ||
    !quantity(x.stale_reserved_quantity) ||
    !isArray(x.issues) ||
    !x.issues.every(v => typeof v === 'string')
  ) {
    invalid();
  }
  return x as InventoryReconciliation;
}
function envelope<T>(result: unknown, parse: (value: unknown) => T): T {
  return parse(readData(result));
}
function pageEnvelope<T>(result: unknown, parse: (value: unknown) => T): InventoryPage<T> {
  if (!isPage(result)) invalid();
  return { data: result.data.map(parse), pagination: result.pagination };
}
function stockResult(x: unknown) {
  if (!isRecord(x) || typeof x.replayed !== 'boolean') invalid();
  const batch = batchRecord(x.batch);
  const movement = movementRecord(x.movement);
  if (batch.id !== movement.batch_id || batch.variant_id !== movement.variant_id) invalid();
  return { ...x, batch, movement, replayed: x.replayed };
}
function statusResult(x: unknown) {
  if (!isRecord(x) || typeof x.changed !== 'boolean') invalid();
  return { ...x, batch: batchRecord(x.batch), changed: x.changed };
}
function matching<T>(value: T, actual: number, expected: number): T {
  if (actual !== expected) invalid();
  return value;
}
export function createInventoryClient(
  session: {
    request: (
      path: string,
      options?: { method?: string; body?: unknown; headers?: { 'Idempotency-Key': string } }
    ) => Promise<unknown>;
  },
  getPermissions: () => string[]
): InventoryClientContract {
  if (typeof session?.request !== 'function' || typeof getPermissions !== 'function') {
    throw new InventoryError('Manager session required.');
  }
  const check = (right: string) => {
    if (!getPermissions().includes(right)) {
      throw new InventoryError(`Manager permission ${right} is required.`);
    }
  };
  const request = session.request.bind(session);
  return Object.freeze<InventoryClientContract>({
    async availability(variantId) {
      check(INVENTORY_PERMISSIONS.read);
      const value = envelope(
        await request(`/admin/inventory/variants/${inventoryId(variantId)}/availability`),
        availabilityRecord
      );
      return matching(value, value.variant_id, inventoryId(variantId));
    },
    async batches(variantId, filters = {}) {
      check(INVENTORY_PERMISSIONS.read);
      return pageEnvelope(
        await request(
          `/admin/inventory/variants/${inventoryId(variantId)}/batches?${inventoryQuery(filters, 'batches')}`
        ),
        x => {
          const value = batchRecord(x);
          return matching(value, value.variant_id, inventoryId(variantId));
        }
      );
    },
    async batch(batchId) {
      check(INVENTORY_PERMISSIONS.read);
      const value = envelope(
        await request(`/admin/inventory/batches/${inventoryId(batchId)}`),
        batchRecord
      );
      return matching(value, value.id, inventoryId(batchId));
    },
    async movements(filters = {}) {
      check(INVENTORY_PERMISSIONS.ledger);
      return pageEnvelope(
        await request(`/admin/inventory/movements?${inventoryQuery(filters, 'movements')}`),
        movementRecord
      );
    },
    async alerts(filters = {}) {
      check(INVENTORY_PERMISSIONS.read);
      return pageEnvelope(
        await request(`/admin/inventory/alerts?${inventoryQuery(filters, 'alerts')}`),
        alertRecord
      );
    },
    async reconciliation(filters = {}) {
      check(INVENTORY_PERMISSIONS.ledger);
      return pageEnvelope(
        await request(
          `/admin/inventory/reconciliation?${inventoryQuery(filters, 'reconciliation')}`
        ),
        reconciliationRecord
      );
    },
    async receive(variantId, form, key) {
      check(INVENTORY_PERMISSIONS.receive);
      if (!isIdempotencyKey(key)) throw new InventoryError('Invalid receipt idempotency key.');
      const value = envelope(
        await request(`/admin/inventory/variants/${inventoryId(variantId)}/batches`, {
          method: 'POST',
          body: receiptPayload(form),
          headers: { 'Idempotency-Key': key },
        }),
        stockResult
      );
      return matching(value, value.batch.variant_id, inventoryId(variantId));
    },
    async adjust(batchId, form, key) {
      check(INVENTORY_PERMISSIONS.adjust);
      if (!isIdempotencyKey(key)) throw new InventoryError('Invalid adjustment idempotency key.');
      const value = envelope(
        await request(`/admin/inventory/batches/${inventoryId(batchId)}/adjustments`, {
          method: 'POST',
          body: adjustmentPayload(form),
          headers: { 'Idempotency-Key': key },
        }),
        stockResult
      );
      return matching(value, value.batch.id, inventoryId(batchId));
    },
    async setStatus(batchId, form) {
      check(INVENTORY_PERMISSIONS.receive);
      const value = envelope(
        await request(`/admin/inventory/batches/${inventoryId(batchId)}/status`, {
          method: 'PATCH',
          body: batchStatusPayload(form),
        }),
        statusResult
      );
      return matching(value, value.batch.id, inventoryId(batchId));
    },
  });
}
// Stock operation metadata, not access/refresh tokens: one pending operation per tab and staff user.
const PREFIX = 'smartstock:n12:inventory:';
export function freshInventoryKey(cryptoSource: Crypto = globalThis.crypto): string {
  if (typeof cryptoSource?.randomUUID === 'function') return `stock-${cryptoSource.randomUUID()}`;
  if (typeof cryptoSource?.getRandomValues === 'function') {
    const bytes = new Uint8Array(16);
    cryptoSource.getRandomValues(bytes);
    return `stock-${Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('')}`;
  }
  throw new InventoryError('A secure browser context is required for inventory changes.');
}
function storeKey(userId: number) {
  return `${PREFIX}${inventoryId(userId)}`;
}
export function validatedStockAttempt(raw: unknown): StockAttempt {
  if (
    !isRecord(raw) ||
    (raw.kind !== 'receipt' && raw.kind !== 'adjustment') ||
    !isIdempotencyKey(raw.key) ||
    typeof raw.startedAt !== 'number' ||
    !Number.isFinite(raw.startedAt) ||
    raw.startedAt <= 0 ||
    !isRecord(raw.payload)
  ) {
    throw new InventoryError('Invalid pending stock operation.');
  }
  const userId = inventoryId(raw.userId);
  const entityId = inventoryId(raw.entityId);
  const payload =
    raw.kind === 'receipt' ? receiptPayload(raw.payload) : adjustmentPayload(raw.payload);
  // Persist exact, canonical backend request payload; do not allow partial/tampered records.
  if (JSON.stringify(payload) !== JSON.stringify(raw.payload)) {
    throw new InventoryError('Pending stock request was modified.');
  }
  return { kind: raw.kind, userId, entityId, payload, key: raw.key, startedAt: raw.startedAt };
}
export function newStockAttempt(
  kind: 'receipt' | 'adjustment',
  userId: number,
  entityId: number,
  form: StockReceiptForm | StockAdjustmentForm,
  key: string = freshInventoryKey()
): StockAttempt {
  if (!has(['receipt', 'adjustment'], kind)) {
    throw new InventoryError('Invalid stock operation type.');
  }
  return validatedStockAttempt({
    kind,
    userId,
    entityId,
    payload:
      kind === 'receipt'
        ? receiptPayload(form as StockReceiptForm)
        : adjustmentPayload(form as StockAdjustmentForm),
    key,
    startedAt: Date.now(),
  });
}
export function readPendingStock(store: StockStore | null, userId: number): PendingStock {
  if (!store) return { corrupt: true }; // fail closed when reliable tab-scoped persistence is unavailable
  let text;
  try {
    text = store.getItem(storeKey(userId));
  } catch {
    return { corrupt: true };
  }
  if (!text) return null;
  try {
    const candidate = validatedStockAttempt(JSON.parse(text));
    if (candidate.userId !== userId) throw new Error('Wrong owner');
    return candidate;
  } catch {
    return { corrupt: true };
  }
}
export function writePendingStock(store: StockStore | null, attempt: StockAttempt): void {
  if (!store) throw new InventoryError('Tab storage is required for a safe retry.');
  const record = validatedStockAttempt(attempt);
  store.setItem(storeKey(record.userId), JSON.stringify(record));
}
export function clearPendingStock(store: StockStore | null, userId: number): void {
  if (!store) throw new InventoryError('Tab storage unavailable.');
  store.removeItem(storeKey(userId));
}
export function inventoryErrorMessage(error: unknown): string {
  return error instanceof Error && error.message ? error.message : 'Inventory request failed.';
}
