/** Primitive guards for untrusted JSON. Domain-specific limits stay in each contract. */
export function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}
export function isArray(value: unknown): value is unknown[] {
  return Array.isArray(value);
}
export function isString(value: unknown): value is string {
  return typeof value === 'string';
}
export function isNonemptyString(value: unknown): value is string {
  return isString(value) && value.trim().length > 0;
}
export function isNullableString(value: unknown): value is string | null {
  return value === null || isString(value);
}
export function isPositiveId(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
}
export function isNonnegativeInteger(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
}
export function isTimestamp(value: unknown): value is string {
  return (
    isString(value) && /([zZ]|[+-]\d\d:\d\d)$/.test(value) && Number.isFinite(Date.parse(value))
  );
}
export function isMember<T extends string>(values: ReadonlySet<T>, value: unknown): value is T {
  return isString(value) && values.has(value as T);
}

export interface Pagination {
  page: number;
  page_size: number;
  total_items: number;
  total_pages: number;
  has_next: boolean;
  has_previous: boolean;
}
export function isPagination(value: unknown): value is Pagination {
  return (
    isRecord(value) &&
    isPositiveId(value.page) &&
    isPositiveId(value.page_size) &&
    value.page_size <= 100 &&
    isNonnegativeInteger(value.total_items) &&
    isNonnegativeInteger(value.total_pages) &&
    typeof value.has_next === 'boolean' &&
    typeof value.has_previous === 'boolean'
  );
}
export type Page<T> = { data: T[]; pagination: Pagination };
export function isPage(value: unknown): value is Page<unknown> {
  return isRecord(value) && isArray(value.data) && isPagination(value.pagination);
}
export function isConsistentPage({ data, pagination: p }: Page<unknown>): boolean {
  return (
    p.total_pages === Math.ceil(p.total_items / p.page_size) &&
    p.has_next === p.page < p.total_pages &&
    p.has_previous === (p.page > 1 && p.total_pages > 0) &&
    data.length <= p.page_size
  );
}
export function isPositiveQuantity(value: unknown): value is string {
  return isString(value) && /^\d{1,12}(?:\.\d{1,3})?$/.test(value) && Number(value) > 0;
}
export function isIdempotencyKey(value: unknown): value is string {
  return isString(value) && /^[A-Za-z0-9][A-Za-z0-9._:-]{7,127}$/.test(value);
}
export function readData(value: unknown): unknown {
  return isRecord(value) ? value.data : undefined;
}
export function isDecimalString(value: unknown): value is string {
  return (
    typeof value === 'string' && /^\d+(?:\.\d+)?$/.test(value) && Number.isFinite(Number(value))
  );
}
