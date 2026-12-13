// Only known customer routes may be used as next= targets. Query values are allowlisted.
import { routeHref } from '../../lib/route-query.ts';
const ROUTES = new Set([
  '/',
  '/cart',
  '/addresses',
  '/checkout',
  '/orders',
  '/assistant',
  '/products',
  '/support',
  '/account',
  '/account/security',
]);
export function safeCustomerReturnTo(value: unknown): string {
  if (
    typeof value !== 'string' ||
    !value.startsWith('/') ||
    value.startsWith('//') ||
    value.length > 600 ||
    /[\\#\u0000-\u001f]/.test(value) ||
    /%(?:2f|5c|2e|00)/i.test(value)
  ) {
    return '/';
  }
  const i = value.indexOf('?');
  const path = i < 0 ? value : value.slice(0, i);
  if (
    !ROUTES.has(path) &&
    !/^\/orders\/[1-9]\d{0,11}$/.test(path) &&
    !/^\/products\/[a-zA-Z0-9_-]{1,120}$/.test(path)
  ) {
    return '/';
  }
  const query = i < 0 ? '' : value.slice(i + 1);
  if (['/checkout', '/orders', '/assistant', '/products'].includes(path)) {
    return routeHref(path, query);
  }
  return path;
}
export function customerLoginHref(next: unknown): string {
  const route = safeCustomerReturnTo(next);
  return `/login?next=${encodeURIComponent(route)}`;
}
