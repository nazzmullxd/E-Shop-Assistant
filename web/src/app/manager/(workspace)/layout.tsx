import { ManagerShell } from '@/features/workspace/manager-shell';
import type { ReactNode } from 'react';
export default function ManagerWorkspaceLayout({ children }: { children: ReactNode }) {
  return <ManagerShell>{children}</ManagerShell>;
}
