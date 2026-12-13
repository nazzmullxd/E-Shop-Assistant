'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';

export function HostingNotice({
  preview,
  frontendOnly,
}: {
  preview: boolean;
  frontendOnly: boolean;
}) {
  const pathname = usePathname();
  if (pathname === '/demo' || (!preview && !frontendOnly)) return null;
  return (
    <aside
      role="status"
      style={{
        padding: '0.75rem 1rem',
        background: '#fff3cd',
        color: '#594500',
        textAlign: 'center',
      }}
    >
      {preview ? 'SmartStock preview. ' : 'SmartStock service setup. '}Shopping, accounts and AI
      support are unavailable until the service is connected.{' '}
      <Link href="/demo" style={{ fontWeight: 700, textDecoration: 'underline' }}>
        Try the working interactive demo →
      </Link>
    </aside>
  );
}
