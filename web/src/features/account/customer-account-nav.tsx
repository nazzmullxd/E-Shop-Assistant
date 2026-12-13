'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

const links = [
  { label: 'My account', href: '/account', key: 'account' },
  { label: 'Account security', href: '/account/security', key: 'security' },
  { label: 'Saved addresses', href: '/addresses', key: 'addresses' },
  { label: 'My orders', href: '/orders', key: 'orders' },
  { label: 'AI assistant', href: '/assistant', key: 'assistant' },
  { label: 'Customer support', href: '/support', key: 'support' },
] as const;

/** Shared customer account navigation. Deliberately uses existing routes only. */
export function CustomerAccountNav({
  active,
}: {
  active: 'addresses' | 'orders' | 'assistant' | 'support' | 'account' | 'security';
}) {
  const pathname = usePathname();
  return (
    <nav className="ss-account-nav" aria-label="Customer account">
      {links.map(link => (
        <Link
          key={link.key}
          href={link.href}
          className={active === link.key ? 'is-current' : ''}
          aria-current={active === link.key || pathname === link.href ? 'page' : undefined}
        >
          <span>{link.label}</span>
          <span className="ss-account-nav-arrow" aria-hidden="true">
            ›
          </span>
        </Link>
      ))}
    </nav>
  );
}
