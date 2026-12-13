import { Suspense } from 'react';
import type { Metadata } from 'next';
import { AccountTokenForm } from '@/features/auth/account-token-form';
export const metadata: Metadata = { referrer: 'no-referrer' };
export default function Page() {
  return (
    <Suspense fallback={<p role="status">Loading invitation…</p>}>
      <AccountTokenForm invitation />
    </Suspense>
  );
}
