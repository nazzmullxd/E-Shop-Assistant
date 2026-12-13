import { Suspense } from 'react';
import { RegisterForm } from '@/features/auth/register-form';
import { AuthLoading } from '@/features/auth/auth-loading';
export default function Page() {
  return (
    <Suspense fallback={<AuthLoading audience="customer" stage="register" />}>
      <RegisterForm />
    </Suspense>
  );
}
