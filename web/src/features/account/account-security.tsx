'use client';
import { useRouter } from 'next/navigation';
import { useCustomerAuth } from '@/features/auth/auth-provider';
import { CustomerAccountLayout } from './customer-account-layout';
import { SessionWorkspace } from '@/features/auth/session-workspace';

export function AccountSecurity() {
  const { session, user } = useCustomerAuth();
  const router = useRouter();
  return (
    <CustomerAccountLayout
      title="Account security"
      description="Manage where your account is signed in."
      active="security"
    >
      <SessionWorkspace
        key={user!.id}
        ownerId={user!.id}
        request={session.request}
        onCurrentRevoked={() => {
          void session
            .logout()
            .catch(() => {})
            .finally(() => router.replace('/login'));
        }}
      />
    </CustomerAccountLayout>
  );
}
