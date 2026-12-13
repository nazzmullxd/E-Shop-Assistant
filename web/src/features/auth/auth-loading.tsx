import { AuthFrame } from './auth-frame';

export function AuthLoading({
  audience,
  stage,
}: {
  audience: 'customer' | 'staff';
  stage: 'login' | 'verify' | 'register';
}) {
  return (
    <AuthFrame
      audience={audience}
      stage={stage}
      title={
        stage === 'verify'
          ? 'Verify your email'
          : stage === 'register'
            ? 'Create an account'
            : 'Sign in'
      }
      subtitle="Preparing your secure account access…"
      asMain={audience === 'staff'}
    >
      <div role="status" className="ss-auth-loading" aria-label="Loading authentication form">
        <span className="ss-skeleton ss-skeleton-label" aria-hidden="true" />
        <span className="ss-skeleton ss-skeleton-control" aria-hidden="true" />
        <span className="ss-skeleton ss-skeleton-label" aria-hidden="true" />
        <span className="ss-skeleton ss-skeleton-control" aria-hidden="true" />
        <span className="ss-skeleton ss-skeleton-control" aria-hidden="true" />
        <span className="ss-auth-loading-text">Loading secure form…</span>
      </div>
    </AuthFrame>
  );
}
