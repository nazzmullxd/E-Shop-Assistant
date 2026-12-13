'use client';

import { useState, type FormEvent } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { AuthFrame } from './auth-frame';
import { FormField } from '@/components/forms';
import { PasswordField } from './password-field';
import { Notice } from '@/components/states';
import { authJourneyHref } from './purchase-intent.ts';
import { useCustomerAuth } from './auth-provider';
import { safeCustomerReturnTo } from './safe-return.ts';

export function LoginForm() {
  const { session, status, user } = useCustomerAuth();
  const router = useRouter();
  const params = useSearchParams();
  const next = safeCustomerReturnTo(params.get('next'));
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy) return;
    setError('');
    setBusy(true);
    try {
      await session.login(email.trim(), password);
      setPassword('');
      router.replace(next);
      router.refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to sign in.');
      setPassword('');
    } finally {
      setBusy(false);
    }
  };
  return (
    <AuthFrame
      audience="customer"
      stage="login"
      title="Sign in to your account"
      subtitle="Welcome back. Enter your details to continue."
    >
      {next !== '/' ? (
        <p className="ss-auth-return-note">
          <span className="ss-auth-return-indicator" aria-hidden="true" /> After signing in, you’ll
          return to {next.split('?')[0]}.
        </p>
      ) : null}
      {status === 'authenticated' ? (
        <div className="ss-auth-result">
          <Notice tone="success">Signed in as {user?.full_name}.</Notice>
          <Link className="ss-auth-primary" href={next}>
            Continue to your account <span aria-hidden="true">→</span>
          </Link>
        </div>
      ) : (
        <>
          {status === 'checking' ? (
            <p className="ss-auth-status" role="status">
              Checking your current session…
            </p>
          ) : null}
          {status === 'unavailable' ? (
            <Notice tone="warning">
              We couldn’t restore your session. You can sign in again or retry the check.
            </Notice>
          ) : null}
          {status === 'wrong_role' ? (
            <Notice tone="warning">
              This sign-in is for customers. Staff members must use the staff portal.
            </Notice>
          ) : null}
          {error ? <Notice tone="danger">{error}</Notice> : null}
          <form onSubmit={submit} className="ss-auth-form" aria-busy={busy}>
            <FormField
              id="login-email"
              label="Email address"
              type="email"
              inputMode="email"
              placeholder="you@example.com"
              value={email}
              onChange={e => setEmail(e.target.value)}
              autoComplete="email"
              maxLength={254}
              disabled={busy}
              required
            />
            <PasswordField
              id="login-password"
              label="Password"
              value={password}
              onChange={e => setPassword(e.target.value)}
              autoComplete="current-password"
              disabled={busy}
              required
            />
            <button
              className="ss-auth-primary"
              disabled={busy || status === 'checking'}
              type="submit"
            >
              {busy ? (
                <>
                  <span className="ss-auth-spinner" aria-hidden="true" />
                  Signing in…
                </>
              ) : (
                <>
                  Sign in <span aria-hidden="true">→</span>
                </>
              )}
            </button>
          </form>
          {status === 'unavailable' ? (
            <button
              type="button"
              className="ss-auth-text-button"
              disabled={busy}
              onClick={() => void session.bootstrap().catch(() => {})}
            >
              Retry session check
            </button>
          ) : null}
          <p className="ss-auth-switch">
            New to SmartStock?{' '}
            <Link href={authJourneyHref('/register', next)}>Create an account</Link>
          </p>
          <div className="ss-auth-secondary-links">
            <Link href="/forgot-password">Forgot your password?</Link>
            <Link href={authJourneyHref('/verify-email', next)}>Verify your email</Link>
            <Link href="/products">Continue as guest</Link>
          </div>
        </>
      )}
    </AuthFrame>
  );
}
