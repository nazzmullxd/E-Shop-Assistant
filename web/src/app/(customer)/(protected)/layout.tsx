import type { ReactNode } from 'react';
import { CustomerGuard } from '@/features/auth/customer-guard';

export default function ProtectedCustomerLayout({ children }: { children: ReactNode }) {
  return <CustomerGuard>{children}</CustomerGuard>;
}
