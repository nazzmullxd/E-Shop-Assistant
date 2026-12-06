'use client';
import {useCustomerAuth} from '@/lib/auth/auth-provider';
import {SupportWorkspace} from '@/components/shared/support-workspace';

export function CustomerSupport() {
  const {user, session} = useCustomerAuth();
  return <SupportWorkspace key={user?.id ?? 'guest'} request={session.request}/>;
}
