import Link from 'next/link';
import type { ReactNode } from 'react';

type AuthFrameProps = {
  audience: 'customer' | 'staff';
  stage: 'login' | 'register' | 'verify' | 'recovery';
  title: string;
  subtitle: string;
  children: ReactNode;
  asMain?: boolean;
};

const copy = {
  customer: {
    eyebrow: 'A simpler way to shop',
    heading: 'Your essentials, all in one place.',
    description:
      'Browse what you need, place orders with confidence, and find every update in one account.',
    points: [
      'Shop from the live catalog',
      'Keep orders and addresses together',
      'Follow each order from placement to delivery',
    ],
    footer: 'Customer account',
  },
  staff: {
    eyebrow: 'Operations workspace',
    heading: 'Stay on top of the work that matters.',
    description:
      'A dedicated workspace for authorized staff to manage products, orders, stock and delivery.',
    points: [
      'Product and category operations',
      'Inventory visibility and adjustments',
      'Orders, fulfillment and delivery',
    ],
    footer: 'Authorized team members only',
  },
} as const;

export function AuthFrame({
  audience,
  stage,
  title,
  subtitle,
  children,
  asMain = false,
}: AuthFrameProps) {
  const text = copy[audience];
  const Component = asMain ? 'main' : 'section';
  return (
    <Component
      id={asMain ? 'main-content' : undefined}
      className={`ss-auth-page ss-auth-${audience} ss-auth-stage-${stage}`}
    >
      <div className="ss-auth-container">
        <header className="ss-auth-topbar">
          <Link className="ss-auth-logo" href="/" aria-label="SmartStock storefront home">
            <span className="ss-auth-logo-mark" aria-hidden="true">
              <span>S</span>
            </span>
            <span>
              SmartStock<span className="ss-auth-logo-dot">.</span>
            </span>
          </Link>
          <Link className="ss-auth-back" href={audience === 'staff' ? '/' : '/products'}>
            <span aria-hidden="true">←</span>{' '}
            {audience === 'staff' ? 'Back to store' : 'Browse products'}
          </Link>
        </header>
        <div className="ss-auth-layout">
          <aside className="ss-auth-story" aria-label="About SmartStock">
            <div className="ss-auth-story-content">
              <span className="ss-auth-eyebrow">
                <span className="ss-auth-eyebrow-dot" aria-hidden="true" />
                {text.eyebrow}
              </span>
              <h2>{text.heading}</h2>
              <p className="ss-auth-story-description">{text.description}</p>
              <div className="ss-auth-visual" aria-hidden="true">
                <div className="ss-auth-visual-window">
                  <div className="ss-auth-visual-header">
                    <span />
                    <span />
                    <span />
                  </div>
                  <div className="ss-auth-visual-body">
                    <div className="ss-auth-visual-main">
                      <span className="ss-auth-visual-overline" />
                      <span className="ss-auth-visual-title" />
                      <span className="ss-auth-visual-line" />
                      <span className="ss-auth-visual-line short" />
                    </div>
                    <div className="ss-auth-visual-check">✓</div>
                  </div>
                  <div className="ss-auth-visual-footer">
                    <span />
                    <span />
                    <span />
                  </div>
                </div>
                <div className="ss-auth-visual-mini">
                  <span className="ss-auth-mini-check">✓</span>
                  <span className="ss-auth-mini-lines">
                    <i />
                    <i />
                  </span>
                </div>
              </div>
              <ul className="ss-auth-benefits">
                {text.points.map(point => (
                  <li key={point}>
                    <span aria-hidden="true" className="ss-auth-benefit-mark">
                      ✓
                    </span>
                    {point}
                  </li>
                ))}
              </ul>
            </div>
            <p className="ss-auth-story-footer">
              Laobaan Bangladesh LTD. <span aria-hidden="true">·</span> {text.footer}
            </p>
          </aside>
          <div className="ss-auth-workspace">
            <div className="ss-auth-form-box">
              <div className="ss-auth-mobile-brand">
                SmartStock <span> / {audience === 'staff' ? 'Staff' : 'Customer'}</span>
              </div>
              <div className="ss-auth-form-heading">
                <span className="ss-auth-form-eyebrow">
                  {audience === 'staff'
                    ? 'STAFF PORTAL'
                    : stage === 'register'
                      ? 'NEW ACCOUNT'
                      : stage === 'verify'
                        ? 'EMAIL VERIFICATION'
                        : stage === 'recovery'
                          ? 'ACCOUNT RECOVERY'
                          : 'WELCOME BACK'}
                </span>
                <h1>{title}</h1>
                <p>{subtitle}</p>
              </div>
              {children}
            </div>
            <p className="ss-auth-form-footer">
              Secure account access <span aria-hidden="true">·</span> SmartStock
            </p>
          </div>
        </div>
        <footer className="ss-auth-bottom">
          © {new Date().getFullYear()} SmartStock <span>Built for straightforward commerce.</span>
        </footer>
      </div>
    </Component>
  );
}
