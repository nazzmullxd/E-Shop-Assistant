// Shared safe route/query helpers. No hashes, caller-controlled redirect origins or secrets.
export const CATALOG_SORTS: readonly string[] = Object.freeze([
  'featured',
  'name_asc',
  'name_desc',
  'price_asc',
  'price_desc',
  'newest',
]);
const QUERY_KEYS: Readonly<Record<string, readonly string[]>> = Object.freeze({
  '/products': ['q', 'category', 'sort_by', 'page'],
  '/checkout': ['address_id'],
  '/assistant': ['conversation_id'],
  '/manager/categories': ['q', 'page', 'edit'],
  '/manager/products': ['q', 'page'],
  '/manager/inventory': ['variant_id'],
  '/manager/orders': ['status', 'page'],
  '/manager/delivery': ['page'],
  '/orders': ['page'],
});
export function normalizedQuery(
  input?: string | URLSearchParams,
  allowedKeys: readonly string[] = []
): URLSearchParams {
  const output = new URLSearchParams();
  const incoming = input instanceof URLSearchParams ? input : new URLSearchParams(input || '');
  for (const key of allowedKeys) {
    const raw = incoming.get(key);
    if (raw == null) continue;
    const value = String(raw)
      .trim()
      .slice(0, key === 'q' ? 100 : 140);
    if (!value || /[\u0000-\u001f]/.test(value)) continue;
    if (
      ['page', 'address_id', 'conversation_id', 'variant_id', 'edit'].includes(key) &&
      !/^[1-9]\d{0,11}$/.test(value)
    ) {
      continue;
    }
    if (key === 'sort_by' && !CATALOG_SORTS.includes(value)) continue;
    if (key === 'status' && !/^[a-z_]{1,50}$/.test(value)) continue;
    output.set(key, value);
  }
  return output;
}
export function routeHref(
  path: string,
  input: string | URLSearchParams = '',
  overrides: Record<string, string | number | null | undefined> = {}
): string {
  if (!Object.prototype.hasOwnProperty.call(QUERY_KEYS, path)) throw new Error('Unsupported route');
  const result = normalizedQuery(input, QUERY_KEYS[path]);
  for (const [key, value] of Object.entries(overrides)) {
    if (!QUERY_KEYS[path].includes(key)) continue;
    if (value == null || value === '') result.delete(key);
    else result.set(key, String(value));
  }
  const validated = normalizedQuery(result, QUERY_KEYS[path]);
  return `${path}${validated.size ? '?' + validated.toString() : ''}`;
}
export function safeMediaPath(source: unknown): string | null {
  if (typeof source !== 'string') return null;
  // Category assets use /media/; managed product media use /api/v1/media/product-images/:id.
  if (/^\/api\/v1\/media\/product-images\/[1-9]\d*$/.test(source)) return source;
  if (!/^\/media\/[a-zA-Z0-9._/-]+$/.test(source) || source.includes('//')) return null;
  const segments = source.split('/');
  return segments.some(x => x === '.' || x === '..') ? null : source;
}
