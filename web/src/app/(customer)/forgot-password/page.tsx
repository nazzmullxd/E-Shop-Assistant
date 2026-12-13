import { Suspense } from 'react';
import { PasswordRecoveryForm } from '@/features/auth/password-recovery-form';

export default function Page() {
  return (
    <Suspense fallback={<p role="status">Loading account recovery…</p>}>
      <PasswordRecoveryForm />
    </Suspense>
  );
}
