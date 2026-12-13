'use client';
import { useRouter } from 'next/navigation';
import { useManagerAuth } from '@/features/auth/manager-auth-provider';
import { SessionWorkspace } from '@/features/auth/session-workspace';

export function StaffSecurity() {
  const { session, user } = useManagerAuth();
  const router = useRouter();
  return (
    <>
      <h1>Account security</h1>
      <SessionWorkspace
        key={user!.id}
        ownerId={user!.id}
        request={session.request}
        onCurrentRevoked={() => {
          void session
            .logout()
            .catch(() => {})
            .finally(() => router.replace('/manager/login'));
        }}
      />
    </>
  );
}
