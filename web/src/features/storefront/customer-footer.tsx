'use client';
import Link from 'next/link';
import { StorefrontIcon } from './storefront-icons';
import { useCustomerAuth } from '@/features/auth/auth-provider';

export function CustomerFooter() {
  const { status } = useCustomerAuth();
  return (
    <footer className="ss-storefront-footer">
      <div className="ss-storefront-width">
        <div className="ss-storefront-footer-top">
          <div>
            <Link href="/" className="ss-storefront-footer-brand">
              <span className="ss-storefront-brand-mark" aria-hidden="true">
                <StorefrontIcon name="box" size={20} />
              </span>{' '}
              SmartStock
            </Link>
            <p>
              Browse products, review availability and manage orders through the customer portal.
            </p>
            <small>Laobaan Bangladesh LTD. · Dhaka, Bangladesh</small>
          </div>
          <nav aria-label="Footer navigation">
            <strong>Explore</strong>
            <Link href="/products">All products</Link>
            <Link href="/cart">Shopping cart</Link>
            <Link href="/orders">My orders</Link>
            <Link href="/assistant">AI assistant</Link>
          </nav>
          <div className="ss-storefront-footer-account">
            <strong>Customer account</strong>
            {status === 'authenticated' ? (
              <>
                <Link href="/addresses">Saved addresses</Link>
                <Link href="/orders">Order history</Link>
              </>
            ) : status === 'checking' ? (
              <span role="status">Checking session…</span>
            ) : (
              <>
                <Link href="/login">Sign in</Link>
                <Link href="/register">Create account</Link>
              </>
            )}
          </div>
        </div>
        <div className="ss-storefront-footer-bottom">
          <span>© {new Date().getFullYear()} SmartStock. Laobaan Bangladesh LTD.</span>
          <span>Business ordering portal</span>
        </div>
      </div>
    </footer>
  );
}
