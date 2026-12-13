import { Suspense } from 'react';
import { LoginForm } from '@/features/auth/login-form';
import { AuthLoading } from '@/features/auth/auth-loading';
export default function Page() {
  return (
    <Suspense fallback={<AuthLoading audience="customer" stage="login" />}>
      <LoginForm />
    </Suspense>
  );
}
