'use client';

import { Fragment, useEffect, type ReactNode } from 'react';
import Link from 'next/link';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { useCustomerAuth } from './auth-provider';
import { customerLoginHref, safeCustomerReturnTo } from './safe-return.ts';
import { EmptyState, PageContainer, SurfaceCard, Notice } from '@/components/states';

export function CustomerGuard({ children }: { children: ReactNode }) {
  const { status, session, user } = useCustomerAuth();
  const pathname = usePathname();
  const params = useSearchParams();
  const router = useRouter();
  const next = safeCustomerReturnTo(`${pathname}${params.size ? '?' + params.toString() : ''}`);
  const loginHref = customerLoginHref(next);
  useEffect(() => {
    if (status === 'guest' || status === 'wrong_role') router.replace(loginHref);
  }, [status, loginHref, router]);
  if (status === 'authenticated' && user) return <Fragment key={user.id}>{children}</Fragment>;
  if (status === 'checking') {
    return (
      <PageContainer>
        <SurfaceCard>
          <p role="status">Checking your customer session…</p>
        </SurfaceCard>
      </PageContainer>
    );
  }
  if (status === 'unavailable') {
    return (
      <PageContainer>
        <SurfaceCard>
          <Notice tone="warning">
            The authentication service could not be reached. Your session has not been confirmed.
          </Notice>
          <button
            type="button"
            className="btn btn-smartstock"
            onClick={() => void session.bootstrap().catch(() => {})}
          >
            Retry session check
          </button>
        </SurfaceCard>
      </PageContainer>
    );
  }
  return (
    <PageContainer>
      <EmptyState
        title="Customer sign-in required"
        message="A customer account is required to access this page."
        actionHref={loginHref}
        actionLabel="Sign in"
      />
      {status === 'wrong_role' ? (
        <p className="text-center">Staff accounts cannot access customer-only pages.</p>
      ) : null}
      <p className="text-center">
        <Link href="/products">Continue browsing products</Link>
      </p>
    </PageContainer>
  );
}
