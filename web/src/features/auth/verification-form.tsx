'use client';

import { useState, type FormEvent } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { AuthFrame } from './auth-frame';
import { FormField } from '@/components/forms';
import { Notice } from '@/components/states';
import { authJourneyHref } from './purchase-intent.ts';
import { useCustomerAuth } from './auth-provider';

export function VerificationForm() {
  const { session } = useCustomerAuth();
  const params = useSearchParams();
  const next = params.get('next');
  const token = params.get('token') || ''; // One-time verification token; never a bearer or refresh token.
  const [email, setEmail] = useState('');
  const [busyAction, setBusyAction] = useState<'verify' | 'resend' | null>(null);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [verified, setVerified] = useState(false);
  const run = async (action: 'verify' | 'resend') => {
    if (busyAction || (action === 'verify' && !token)) return;
    setBusyAction(action);
    setError('');
    setMessage('');
    try {
      const verifying = action === 'verify';
      const response = (
        verifying
          ? await session.request('/auth/email/verify', {
              auth: false,
              method: 'POST',
              body: { token },
            })
          : await session.request('/auth/email/resend-verification', {
              auth: false,
              method: 'POST',
              body: { email: email.trim() },
            })
      ) as { data?: { message?: string } };
      setMessage(
        response?.data?.message ||
          (verifying
            ? 'Your email has been verified.'
            : 'If this address is eligible, a verification email will be sent.')
      );
      if (verifying) {
        setVerified(true);
        window.history.replaceState(
          window.history.state,
          '',
          authJourneyHref('/verify-email', next)
        );
      }
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : action === 'verify'
            ? 'Unable to verify your email. The link may be expired or already used.'
            : 'Unable to request a verification email.'
      );
    } finally {
      setBusyAction(null);
    }
  };
  const resend = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    return run('resend');
  };
  return (
    <AuthFrame
      audience="customer"
      stage="verify"
      title="Verify your email"
      subtitle="One more step to activate your customer account."
    >
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {message ? <Notice tone="success">{message}</Notice> : null}
      {verified ? (
        <div className="ss-auth-result">
          <h2 className="ss-auth-result-title">Email confirmed</h2>
          <p>You can now sign in using your email and password.</p>
          <Link className="ss-auth-primary" href={authJourneyHref('/login', next)}>
            Go to sign in <span aria-hidden="true">→</span>
          </Link>
        </div>
      ) : (
        <>
          <div className="ss-auth-verification-instructions">
            <span className="ss-auth-mail-icon" aria-hidden="true">
              ✉
            </span>
            <div>
              <h2>{token ? 'Verification link ready' : 'Check your email'}</h2>
              <p>
                {token
                  ? 'Confirm the address associated with this link.'
                  : 'Open the link sent to your email. If it has expired or you did not receive one, request a new link below.'}
              </p>
            </div>
          </div>
          {token ? (
            <button
              type="button"
              className="ss-auth-primary"
              disabled={!!busyAction}
              onClick={() => void run('verify')}
            >
              {busyAction === 'verify' ? (
                <>
                  <span className="ss-auth-spinner" aria-hidden="true" />
                  Verifying…
                </>
              ) : (
                <>
                  Verify email address <span aria-hidden="true">→</span>
                </>
              )}
            </button>
          ) : null}
          <div className="ss-auth-divider">
            <span>Need another link?</span>
          </div>
          <form className="ss-auth-form" onSubmit={resend} aria-busy={busyAction === 'resend'}>
            <FormField
              id="resend-email"
              label="Email address"
              type="email"
              inputMode="email"
              placeholder="you@example.com"
              required
              maxLength={254}
              autoComplete="email"
              value={email}
              onChange={e => setEmail(e.target.value)}
              disabled={!!busyAction}
            />
            <button className="ss-auth-secondary-button" disabled={!!busyAction} type="submit">
              {busyAction === 'resend' ? (
                <>
                  <span className="ss-auth-spinner" aria-hidden="true" />
                  Sending request…
                </>
              ) : (
                'Send another verification link'
              )}
            </button>
          </form>
          <p className="ss-auth-smallprint">
            For security, this form does not confirm whether an email address belongs to an account.
            Delivery requires a configured email service.
          </p>
        </>
      )}
      <div className="ss-auth-secondary-links">
        <Link href={authJourneyHref('/login', next)}>Back to sign in</Link>
        <Link href={authJourneyHref('/register', next)}>Create an account</Link>
      </div>
    </AuthFrame>
  );
}
