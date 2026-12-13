'use client';
import { useCustomerAuth } from '@/features/auth/auth-provider';
import { SupportWorkspace } from './support-workspace';

export function CustomerSupport() {
  const { user, session } = useCustomerAuth();
  return <SupportWorkspace key={user?.id ?? 'guest'} request={session.request} />;
}
