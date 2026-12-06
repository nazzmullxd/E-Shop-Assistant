import type { NextConfig } from 'next';
import { apiRewrite, resolveApiOrigin } from './config/api-origin.ts';

// Rewrites are resolved on the Next.js server, NOT in the browser.
// API_INTERNAL_ORIGIN may be http://api:8000 in Docker (migration Part N14).
const upstream = resolveApiOrigin();

const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  output: 'standalone',
  async rewrites() {
    return [apiRewrite(upstream), {source: '/media/:path*', destination: `${upstream}/media/:path*`}];
  },
  async headers() {
    return [
      {
        source: '/:path*',
        headers: [
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'X-Frame-Options', value: 'DENY' },
          { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
        ],
      },
      ...['/verify-email', '/reset-password', '/accept-staff-invitation', '/account/verify-email-change'].map(source => ({
        source,
        headers: [{ key: 'Referrer-Policy', value: 'no-referrer' }],
      })),
      {
        source: '/api/v1/:path*',
        headers: [
          { key: 'Cache-Control', value: 'private, no-store' },
          { key: 'X-Content-Type-Options', value: 'nosniff' },
        ],
      },
    ];
  },
};

export default nextConfig;
