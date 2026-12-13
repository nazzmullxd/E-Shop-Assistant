'use client';
import { useState, type FormEvent } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { useManagerAuth } from './manager-auth-provider';
import { safeManagerReturnTo } from '@/features/workspace/workspace-access.ts';
import { FormField } from '@/components/forms';
import { PasswordField } from './password-field';
import { AuthFrame } from './auth-frame';
import { Notice } from '@/components/states';
export function ManagerLoginForm() {
  const { session, status, user } = useManagerAuth();
  const params = useSearchParams();
  const router = useRouter();
  const next = safeManagerReturnTo(params.get('next'));
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy) return;
    setError('');
    setBusy(true);
    try {
      await session.login(username, password);
      setPassword('');
      router.replace(next);
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to sign in.');
      setPassword('');
    } finally {
      setBusy(false);
    }
  };
  return (
    <AuthFrame
      audience="staff"
      stage="login"
      title="Sign in to your workspace"
      subtitle="Use your authorized staff credentials to continue."
      asMain
    >
      {next !== '/manager' ? (
        <p className="ss-auth-return-note">
          <span className="ss-auth-return-indicator" aria-hidden="true" /> You’ll return to {next}{' '}
          after signing in.
        </p>
      ) : null}
      {status === 'authenticated' ? (
        <div className="ss-auth-result">
          <Notice tone="success">Signed in as {user?.full_name}.</Notice>
          <Link className="ss-auth-primary" href={next}>
            Continue to workspace <span aria-hidden="true">→</span>
          </Link>
        </div>
      ) : (
        <>
          {status === 'checking' ? (
            <p className="ss-auth-status" role="status">
              Checking staff session…
            </p>
          ) : null}
          {status === 'wrong_role' ? (
            <Notice tone="warning">Only authorized staff accounts can enter this workspace.</Notice>
          ) : null}
          {status === 'forbidden' ? (
            <Notice tone="danger">
              Your account does not have permission to access this workspace.
            </Notice>
          ) : null}
          {status === 'unavailable' ? (
            <Notice tone="warning">
              Could not restore your staff session. Try signing in or retry the check.
            </Notice>
          ) : null}
          {error ? <Notice tone="danger">{error}</Notice> : null}
          <form className="ss-auth-form" onSubmit={submit} aria-busy={busy}>
            <FormField
              id="staff-username"
              label="Staff username"
              placeholder="Enter staff username"
              value={username}
              onChange={e => setUsername(e.target.value)}
              maxLength={100}
              autoComplete="username"
              disabled={busy}
              required
            />
            <PasswordField
              id="staff-password"
              label="Password"
              value={password}
              onChange={e => setPassword(e.target.value)}
              autoComplete="current-password"
              disabled={busy}
              required
            />
            <button
              className="ss-auth-primary"
              type="submit"
              disabled={busy || status === 'checking'}
            >
              {busy ? (
                <>
                  <span className="ss-auth-spinner" aria-hidden="true" />
                  Signing in…
                </>
              ) : (
                <>
                  Sign in to workspace <span aria-hidden="true">→</span>
                </>
              )}
            </button>
          </form>
          {status === 'unavailable' ? (
            <button
              type="button"
              disabled={busy}
              className="ss-auth-text-button"
              onClick={() => void session.bootstrap().catch(() => {})}
            >
              Retry session check
            </button>
          ) : null}
          <p className="ss-auth-staff-notice">
            <span aria-hidden="true">◇</span> Access is restricted to authorized team members.
          </p>
        </>
      )}
      <div className="ss-auth-secondary-links">
        <Link href="/forgot-password">Forgot password?</Link>
        <Link href="/">Visit customer storefront</Link>
      </div>
    </AuthFrame>
  );
}
