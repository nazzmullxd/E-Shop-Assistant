/** Allowlisted mapping for existing static hash bookmarks, never an arbitrary redirect. */
const CUSTOMER_ROUTES = new Set([
  '/',
  '/products',
  '/cart',
  '/login',
  '/register',
  '/verify-email',
  '/addresses',
  '/checkout',
  '/orders',
  '/assistant',
]);
const MANAGER_ROUTES = new Set([
  '/',
  '/categories',
  '/products',
  '/inventory',
  '/orders',
  '/delivery',
]);
const QUERY_KEYS = new Set(['q', 'category', 'sort', 'page', 'status', 'variant_id', 'token']);

export function legacyRouteDestination(pathname, hash, search = '') {
  if (pathname === '/verify-email/index.html') {
    const token = new URLSearchParams(search).get('token');
    if (token !== null && token.length <= 1024) {
      return `/verify-email?token=${encodeURIComponent(token)}`;
    }
    return '/verify-email';
  }
  const manager = pathname === '/manager.html';
  if (!manager && pathname !== '/index.html') return null;
  const fallback = manager ? '/manager' : '/';
  if (!hash || hash === '#' || hash === '#/') return fallback;
  if (!hash.startsWith('#/') || hash.length > 2048 || /[\\\u0000-\u001f\u007f]/.test(hash)) {
    return fallback;
  }
  const route = hash.slice(1);
  if (route.startsWith('//')) return fallback;
  let parsed;
  try {
    parsed = new URL(route, 'https://internal.invalid');
  } catch {
    return fallback;
  }
  if (
    parsed.origin !== 'https://internal.invalid' ||
    parsed.hash ||
    parsed.pathname.includes('//')
  ) {
    return fallback;
  }
  const path = parsed.pathname;
  let allowed = (manager ? MANAGER_ROUTES : CUSTOMER_ROUTES).has(path);
  if (!allowed && manager) allowed = /^\/(?:orders|products)\/[1-9][0-9]*$/.test(path);
  if (!allowed && !manager) {
    allowed = /^\/orders\/[1-9][0-9]*$/.test(path) || /^\/products\/[A-Za-z0-9_-]+$/.test(path);
  }
  if (!allowed) return fallback;
  const query = new URLSearchParams();
  for (const [key, value] of parsed.searchParams) {
    if (QUERY_KEYS.has(key) && value.length <= 1024) query.append(key, value);
  }
  const nextPath = (manager ? '/manager' : '') + (manager && path === '/' ? '' : path);
  return `${nextPath}${query.size ? `?${query}` : ''}`;
}

if (typeof window !== 'undefined' && window.location) {
  const target = legacyRouteDestination(
    window.location.pathname,
    window.location.hash,
    window.location.search
  );
  if (target) window.location.replace(target);
}
