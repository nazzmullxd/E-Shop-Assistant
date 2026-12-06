import {Suspense} from 'react';
import {PasswordRecoveryForm} from '@/components/customer/password-recovery-form';

export default function Page() {
  return <Suspense fallback={<p role="status">Loading password reset…</p>}><PasswordRecoveryForm reset/></Suspense>;
}
