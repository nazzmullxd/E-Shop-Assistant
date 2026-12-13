'use client';
import { useManagerAuth } from '@/features/auth/manager-auth-provider';
import { canManage } from '@/features/workspace/workspace-access.ts';
import { SupportWorkspace } from './support-workspace';

export function ManagerSupport({ ticketId }: { ticketId: number | null }) {
  const { user, permissions, session } = useManagerAuth();
  if (!canManage(user, permissions, 'support.tickets.read')) {
    return <p role="alert">Support access is required.</p>;
  }
  return (
    <SupportWorkspace
      key={`${user?.id}:${permissions.join('|')}`}
      request={session.request}
      staff
      initialTicketId={ticketId}
      canReply={permissions.includes('support.tickets.reply')}
      canUpdate={permissions.includes('support.tickets.update')}
      canNote={permissions.includes('support.tickets.internal_note')}
    />
  );
}
