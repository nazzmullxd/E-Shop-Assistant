'use client';

import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { useCustomerAuth } from './auth-provider';
import { AuthFrame } from './auth-frame';
import { FormField } from '@/components/forms';
import { PasswordField } from './password-field';
import { Notice } from '@/components/states';
import { isRecord, isString, readData } from '@/lib/wire-validation.ts';

export function PasswordRecoveryForm({ reset = false }: { reset?: boolean }) {
  const params = useSearchParams();
  const { session } = useCustomerAuth();
  const [token, setToken] = useState(() => (reset ? (params.get('token') ?? '') : ''));
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const gate = useRef(false);
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    if (reset) window.history.replaceState(window.history.state, '', '/reset-password');
    return () => {
      mounted.current = false;
    };
  }, [reset]);
  const validToken = token.length >= 32 && token.length <= 512;
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (gate.current || (reset && !validToken)) return;
    if (reset && password !== confirmation) {
      setError('The passwords do not match.');
      return;
    }
    gate.current = true;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const raw = await session.request(reset ? '/auth/password/reset' : '/auth/password/forgot', {
        auth: false,
        method: 'POST',
        body: reset
          ? { token, new_password: password, confirm_password: confirmation }
          : { email: email.trim() },
      });
      const data = readData(raw);
      if (!isRecord(data) || !isString(data.message) || !data.message.trim()) {
        throw new TypeError('The password recovery response could not be confirmed.');
      }
      if (!mounted.current) return;
      setMessage(data.message);
      setDone(true);
      setPassword('');
      setConfirmation('');
      setToken('');
      if (reset) void session.logout().catch(() => {});
    } catch (error) {
      if (mounted.current) {
        setError(error instanceof Error ? error.message : 'The request could not be completed.');
      }
    } finally {
      gate.current = false;
      if (mounted.current) setBusy(false);
    }
  };
  return (
    <AuthFrame
      audience="customer"
      stage="recovery"
      title={reset ? 'Choose a new password' : 'Recover your account'}
      subtitle={
        reset
          ? 'Set a new password using the link sent to your email.'
          : 'Enter your email address to request a password reset link.'
      }
    >
      {error && <Notice tone="danger">{error}</Notice>}
      {message && <Notice tone="success">{message}</Notice>}
      {!done && reset && !validToken ? (
        <Notice tone="warning">This reset link is missing or invalid. Request a new link.</Notice>
      ) : (
        !done && (
          <form className="ss-auth-form" onSubmit={submit} aria-busy={busy}>
            {reset ? (
              <>
                <PasswordField
                  id="recovery-password"
                  label="New password"
                  required
                  minLength={12}
                  maxLength={128}
                  autoComplete="new-password"
                  disabled={busy}
                  value={password}
                  onChange={event => setPassword(event.target.value)}
                />
                <PasswordField
                  id="recovery-confirm"
                  label="Confirm new password"
                  required
                  minLength={12}
                  maxLength={128}
                  autoComplete="new-password"
                  disabled={busy}
                  value={confirmation}
                  onChange={event => setConfirmation(event.target.value)}
                />
                <p className="ss-auth-smallprint">
                  Use 12–128 characters. Your existing sessions will be revoked.
                </p>
              </>
            ) : (
              <FormField
                id="recovery-email"
                label="Email address"
                type="email"
                autoComplete="email"
                required
                maxLength={254}
                disabled={busy}
                value={email}
                onChange={event => setEmail(event.target.value)}
              />
            )}
            <button className="ss-auth-primary" type="submit" disabled={busy}>
              {busy ? 'Sending…' : reset ? 'Reset password' : 'Send reset link'}
            </button>
          </form>
        )
      )}
      <div className="ss-auth-secondary-links">
        <Link href="/login">Customer sign in</Link>
        <Link href="/manager/login">Staff sign in</Link>
        {reset && <Link href="/forgot-password">Request a new reset link</Link>}
      </div>
    </AuthFrame>
  );
}
