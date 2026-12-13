import type { ReactNode } from 'react';
import { CustomerChrome } from '@/features/storefront/customer-chrome';
import { CustomerAuthProvider } from '@/features/auth/auth-provider';
export default function CustomerLayout({ children }: { children: ReactNode }) {
  return (
    <CustomerAuthProvider>
      <CustomerChrome>{children}</CustomerChrome>
    </CustomerAuthProvider>
  );
}
