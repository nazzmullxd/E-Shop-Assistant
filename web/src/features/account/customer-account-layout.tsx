import type { ReactNode } from 'react';
import { CustomerAccountNav } from './customer-account-nav';

export function CustomerAccountLayout({
  title,
  description,
  eyebrow = 'Your account',
  active,
  actions,
  children,
}: {
  title: string;
  description: string;
  eyebrow?: string;
  active: 'addresses' | 'orders' | 'assistant' | 'account' | 'security';
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="ss-account-page ss-customer-workspace">
      <header className="ss-account-heading">
        <div>
          <span className="ss-account-eyebrow">{eyebrow}</span>
          <h1 tabIndex={-1} id="ss-account-title">
            {title}
          </h1>
          <p>{description}</p>
        </div>
        {actions ? <div className="ss-account-heading-actions">{actions}</div> : null}
      </header>
      <CustomerAccountNav active={active} />
      {children}
    </div>
  );
}
