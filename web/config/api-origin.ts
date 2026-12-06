/** Server-only, side-effect-free FastAPI rewrite configuration. */
const DEFAULT_API_ORIGIN = 'http://127.0.0.1:8000';

export function resolveApiOrigin(env: NodeJS.ProcessEnv = process.env): string {
  const supplied = env.API_INTERNAL_ORIGIN?.trim();
  const input = supplied || DEFAULT_API_ORIGIN;
  let url;
  try {
    url = new URL(input);
  } catch {
    throw new Error('API_INTERNAL_ORIGIN must be an absolute HTTP(S) origin.');
  }
  if (!['http:', 'https:'].includes(url.protocol) ||
      url.username || url.password || url.pathname !== '/' ||
      url.search || url.hash || !url.hostname || input !== url.origin) {
    throw new Error('API_INTERNAL_ORIGIN must contain only an HTTP(S) scheme, host, and optional port.');
  }
  return url.origin;
}

export function apiRewrite(origin: string) {
  return {
    source: '/api/v1/:path*',
    destination: `${origin}/api/v1/:path*`,
  };
}
