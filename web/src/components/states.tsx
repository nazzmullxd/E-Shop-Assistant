import Link from 'next/link';
import type { ReactNode } from 'react';

export function PageContainer({
  children,
  className = '',
}: {
  children: ReactNode;
  className?: string;
}) {
  return <div className={`container-xl storefront-page-shell ${className}`.trim()}>{children}</div>;
}
export function SurfaceCard({
  children,
  className = '',
}: {
  children: ReactNode;
  className?: string;
}) {
  return <section className={`surface-card ${className}`.trim()}>{children}</section>;
}
export function Notice({
  children,
  tone = 'info',
}: {
  children: ReactNode;
  tone?: 'info' | 'success' | 'warning' | 'danger';
}) {
  return (
    <div className={`alert alert-${tone}`} role={tone === 'danger' ? 'alert' : 'status'}>
      {children}
    </div>
  );
}
export function LoadingState({ label = 'Loading…' }: { label?: string }) {
  return (
    <PageContainer>
      <SurfaceCard>
        <p className="manager-muted mb-0" role="status">
          {label}
        </p>
      </SurfaceCard>
    </PageContainer>
  );
}
export function EmptyState({
  title,
  message,
  actionLabel,
  actionHref = '/products',
}: {
  title: string;
  message: string;
  actionLabel?: string;
  actionHref?: string;
}) {
  return (
    <section className="storefront-empty">
      <h2>{title}</h2>
      <p>{message}</p>
      {actionLabel ? (
        <Link className="btn btn-smartstock" href={actionHref}>
          {actionLabel}
        </Link>
      ) : null}
    </section>
  );
}
export function ErrorState({
  title = 'Unable to load this page',
  message = 'Please try again.',
  href = '/',
  linkText = 'Return home',
}: {
  title?: string;
  message?: string;
  href?: string;
  linkText?: string;
}) {
  return (
    <PageContainer>
      <SurfaceCard>
        <h1 className="h4 fw-bold">{title}</h1>
        <p className="manager-muted">{message}</p>
        <Link className="btn btn-smartstock" href={href}>
          {linkText}
        </Link>
      </SurfaceCard>
    </PageContainer>
  );
}

export function SectionError({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <PageContainer>
      <SurfaceCard>
        <h1 className="h4 fw-bold">Unable to load this section</h1>
        <Notice tone="danger">
          The page could not be displayed. If you were completing an operation, check its latest
          status before trying again.
        </Notice>
        <button className="btn btn-smartstock" type="button" onClick={reset}>
          Try again
        </button>
      </SurfaceCard>
    </PageContainer>
  );
}

export function SectionLoading() {
  return <LoadingState label="Loading this section…" />;
}

export function SectionNotFound() {
  return <ErrorState title="Page not found" message="The requested section could not be found." />;
}
