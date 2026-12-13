import type { Metadata } from 'next';
import type { ReactNode } from 'react';
import { HostingNotice } from '@/components/hosting-notice';
import '../styles/base.css';
import '../styles/tokens.css';
import '../styles/auth.css';
import '../styles/manager-workspace.css';
import '../styles/customer.css';
import '../styles/account.css';

export const metadata: Metadata = {
  title: 'SmartStock | AI-Powered E-Shopping',
  description:
    'SmartStock combines e-shopping, stock management, AI customer support, and management assistance.',
  robots: { index: false, follow: false }, // Keep pre-release deployments out of search results.
};
export default function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <html lang="en">
      <head>
        {/* eslint-disable-next-line @next/next/no-css-tags -- Keep the pinned local Bootstrap stylesheet in its established position. */}
        <link rel="stylesheet" href="/vendor/bootstrap-5.3.3.min.css" />
      </head>
      <body className="shop-page smartstock-home">
        <HostingNotice
          preview={process.env.SMARTSTOCK_PREVIEW_ONLY === '1'}
          frontendOnly={process.env.SMARTSTOCK_FRONTEND_ONLY === '1'}
        />
        <a className="skip-navigation" href="#main-content">
          Skip to main content
        </a>
        {children}
      </body>
    </html>
  );
}
