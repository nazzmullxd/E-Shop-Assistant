'use client';
import { usePathname } from 'next/navigation';
import { Suspense, type ReactNode } from 'react';
import { CustomerHeader } from './customer-header';
import { CustomerFooter } from './customer-footer';

const authPaths = new Set([
  '/login',
  '/register',
  '/verify-email',
  '/forgot-password',
  '/reset-password',
  '/accept-staff-invitation',
  '/account/verify-email-change',
]);
export function CustomerChrome({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const standalone = authPaths.has(pathname);
  return (
    <div className={standalone ? 'ss-customer-auth-shell' : 'ss-storefront'}>
      {!standalone ? <CustomerHeader /> : null}
      <main id="main-content" className={standalone ? 'ss-auth-route' : 'storefront-main'}>
        <Suspense
          fallback={
            <div className="ss-page-pending" role="status">
              Loading page…
            </div>
          }
        >
          {children}
        </Suspense>
      </main>
      {!standalone ? <CustomerFooter /> : null}
    </div>
  );
}
