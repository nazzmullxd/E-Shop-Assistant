/** Server-only, side-effect-free FastAPI rewrite configuration. */
import { isIP } from 'node:net';

const DEFAULT_API_ORIGIN = 'http://127.0.0.1:8000';

export function resolveApiOrigin(env: NodeJS.ProcessEnv = process.env): string | null {
  const supplied = env.API_INTERNAL_ORIGIN?.trim();
  if (env.SMARTSTOCK_FRONTEND_ONLY === '1') {
    if (
      env.VERCEL !== '1' ||
      !['preview', 'production'].includes(env.VERCEL_ENV || '') ||
      supplied ||
      env.SMARTSTOCK_PREVIEW_ONLY === '1'
    ) {
      throw new Error(
        'SMARTSTOCK_FRONTEND_ONLY requires Vercel Preview or Production, no API_INTERNAL_ORIGIN, and no preview-only flag.'
      );
    }
    return null;
  }
  if (env.SMARTSTOCK_PREVIEW_ONLY === '1') {
    if (env.VERCEL !== '1' || env.VERCEL_ENV !== 'preview' || supplied) {
      throw new Error(
        'SMARTSTOCK_PREVIEW_ONLY requires a Vercel Preview with no API_INTERNAL_ORIGIN.'
      );
    }
    return null;
  }
  if (env.VERCEL === '1' && !supplied) {
    throw new Error(
      'API_INTERNAL_ORIGIN is required on Vercel. Set the HTTPS backend origin before building.'
    );
  }
  const input = supplied || DEFAULT_API_ORIGIN;
  let url;
  try {
    url = new URL(input);
  } catch {
    throw new Error('API_INTERNAL_ORIGIN must be an absolute HTTP(S) origin.');
  }
  if (
    !['http:', 'https:'].includes(url.protocol) ||
    url.username ||
    url.password ||
    url.pathname !== '/' ||
    url.search ||
    url.hash ||
    !url.hostname ||
    input !== url.origin
  ) {
    throw new Error(
      'API_INTERNAL_ORIGIN must contain only an HTTP(S) scheme, host, and optional port.'
    );
  }
  if (env.VERCEL === '1') {
    const hostname = url.hostname.replace(/^\[|\]$/g, '').toLowerCase();
    if (
      url.protocol !== 'https:' ||
      isIP(hostname) ||
      !hostname.includes('.') ||
      !/^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(
        hostname
      ) ||
      /(?:^|\.)(?:localhost|local|internal|lan|home|localdomain|invalid|test|example)$/.test(
        hostname
      )
    ) {
      throw new Error('API_INTERNAL_ORIGIN on Vercel must use HTTPS and a public DNS hostname.');
    }
    for (const key of [
      'VERCEL_URL',
      'VERCEL_BRANCH_URL',
      'VERCEL_PROJECT_PRODUCTION_URL',
      'APP_PUBLIC_ORIGIN',
    ]) {
      const frontend = env[key]?.trim();
      if (!frontend) continue;
      let frontendHost;
      try {
        frontendHost = new URL(frontend.includes('://') ? frontend : `https://${frontend}`)
          .hostname;
      } catch {
        throw new Error(`${key} must identify a valid frontend origin.`);
      }
      if (frontendHost.toLowerCase() === url.hostname.toLowerCase()) {
        throw new Error(
          'API_INTERNAL_ORIGIN must point to the backend, not the frontend hostname.'
        );
      }
    }
  }
  return url.origin;
}

export function apiRewrite(origin: string) {
  return {
    source: '/api/v1/:path*',
    destination: `${origin}/api/v1/:path*`,
  };
}
