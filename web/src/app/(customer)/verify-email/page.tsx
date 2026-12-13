import { Suspense } from 'react';
import { VerificationForm } from '@/features/auth/verification-form';
import { AuthLoading } from '@/features/auth/auth-loading';
export default function Page() {
  return (
    <Suspense fallback={<AuthLoading audience="customer" stage="verify" />}>
      <VerificationForm />
    </Suspense>
  );
}
