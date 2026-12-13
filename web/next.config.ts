import type { NextConfig } from 'next';
import { apiRewrite, resolveApiOrigin } from './api-origin.ts';

// Rewrites are resolved on the Next.js server, NOT in the browser.
// Docker uses private DNS; Vercel requires an explicit HTTPS backend.
const upstream = resolveApiOrigin();

const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  output: 'standalone',
  async rewrites() {
    return {
      beforeFiles: [
        ...(upstream
          ? [
              apiRewrite(upstream),
              { source: '/media/:path*', destination: `${upstream}/media/:path*` },
            ]
          : []),
        { source: '/index.html', destination: '/_compat/bridge.html' },
        { source: '/manager.html', destination: '/_compat/bridge.html' },
      ],
    };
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
      ...[
        '/verify-email',
        '/reset-password',
        '/accept-staff-invitation',
        '/account/verify-email-change',
        '/verify-email/index.html',
        '/index.html',
        '/manager.html',
        '/_compat/bridge.html',
      ].map(source => ({
        source,
        headers: [
          { key: 'Referrer-Policy', value: 'no-referrer' },
          { key: 'Cache-Control', value: 'private, no-store' },
        ],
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
