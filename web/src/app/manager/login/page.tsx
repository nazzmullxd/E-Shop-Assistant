import { Suspense } from 'react';
import { ManagerLoginForm } from '@/features/auth/manager-login-form';
import { AuthLoading } from '@/features/auth/auth-loading';
export default function ManagerLogin() {
  return (
    <Suspense fallback={<AuthLoading audience="staff" stage="login" />}>
      <ManagerLoginForm />
    </Suspense>
  );
}
