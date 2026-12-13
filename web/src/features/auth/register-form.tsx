'use client';

import { useState, type FormEvent } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { AuthFrame } from './auth-frame';
import { FormField } from '@/components/forms';
import { PasswordField } from './password-field';
import { Notice } from '@/components/states';
import { authJourneyHref } from './purchase-intent.ts';
import { useCustomerAuth } from './auth-provider';

export function RegisterForm() {
  const { session } = useCustomerAuth();
  const next = useSearchParams().get('next');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [fieldError, setFieldError] = useState('');
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (busy) return;
    setError('');
    setMessage('');
    setFieldError('');
    if (password !== confirm) {
      setFieldError('Passwords do not match.');
      return;
    }
    if (password.length < 12) {
      setError('Use a password of at least 12 characters.');
      return;
    }
    setBusy(true);
    try {
      const result = (await session.request('/auth/customer/register', {
        auth: false,
        method: 'POST',
        body: {
          full_name: name.trim(),
          email: email.trim(),
          phone: phone.trim() || null,
          password,
        },
      })) as { data?: { message?: string } };
      setMessage(
        result?.data?.message || 'If this address is eligible, a verification email will be sent.'
      );
      setPassword('');
      setConfirm('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to register.');
    } finally {
      setBusy(false);
    }
  };
  return (
    <AuthFrame
      audience="customer"
      stage="register"
      title="Create an account"
      subtitle="A few details, and you’re ready to shop."
    >
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {message ? (
        <div className="ss-auth-result">
          <Notice tone="success">{message}</Notice>
          <h2 className="ss-auth-result-title">Check your inbox</h2>
          <p>
            Follow the verification link to activate your account. Registration does not
            automatically sign you in. Email delivery depends on the configured email service.
          </p>
          <div className="ss-auth-result-actions">
            <Link className="ss-auth-primary" href={authJourneyHref('/verify-email', next)}>
              Verify or resend email <span aria-hidden="true">→</span>
            </Link>
            <Link className="ss-auth-secondary-button" href={authJourneyHref('/login', next)}>
              Back to sign in
            </Link>
          </div>
        </div>
      ) : (
        <>
          <form onSubmit={submit} className="ss-auth-form" aria-busy={busy}>
            <div className="ss-auth-form-section">
              <span className="ss-auth-section-label">PERSONAL DETAILS</span>
              <FormField
                id="register-name"
                label="Full name"
                placeholder="Your full name"
                value={name}
                onChange={e => setName(e.target.value)}
                autoComplete="name"
                required
                maxLength={150}
                disabled={busy}
              />
              <div className="ss-auth-form-grid">
                <FormField
                  id="register-email"
                  label="Email address"
                  type="email"
                  inputMode="email"
                  placeholder="you@example.com"
                  value={email}
                  onChange={e => setEmail(e.target.value)}
                  autoComplete="email"
                  required
                  maxLength={254}
                  disabled={busy}
                />
                <FormField
                  id="register-phone"
                  label="Phone (optional)"
                  type="tel"
                  placeholder="Phone number"
                  value={phone}
                  onChange={e => setPhone(e.target.value)}
                  autoComplete="tel"
                  maxLength={30}
                  disabled={busy}
                />
              </div>
            </div>
            <div className="ss-auth-form-section">
              <span className="ss-auth-section-label">ACCOUNT SECURITY</span>
              <PasswordField
                id="register-password"
                label="Password"
                value={password}
                onChange={e => {
                  setPassword(e.target.value);
                  setFieldError('');
                }}
                autoComplete="new-password"
                required
                minLength={12}
                maxLength={128}
                hint="Use at least 12 characters."
                disabled={busy}
              />
              <PasswordField
                id="register-confirm"
                label="Confirm password"
                value={confirm}
                onChange={e => {
                  setConfirm(e.target.value);
                  setFieldError('');
                }}
                autoComplete="new-password"
                required
                minLength={12}
                maxLength={128}
                error={fieldError}
                disabled={busy}
              />
            </div>
            <button className="ss-auth-primary" disabled={busy} type="submit">
              {busy ? (
                <>
                  <span className="ss-auth-spinner" aria-hidden="true" />
                  Creating account…
                </>
              ) : (
                <>
                  Create account <span aria-hidden="true">→</span>
                </>
              )}
            </button>
          </form>
          <p className="ss-auth-switch">
            Already have an account? <Link href={authJourneyHref('/login', next)}>Sign in</Link>
          </p>
          <div className="ss-auth-secondary-links">
            <Link href={authJourneyHref('/verify-email', next)}>Resend verification link</Link>
          </div>
        </>
      )}
    </AuthFrame>
  );
}
