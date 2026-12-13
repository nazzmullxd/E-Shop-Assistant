'use client';

import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { useCustomerAuth } from './auth-provider';
import { accountMessage, createAccountClient } from '@/features/account/account-client.ts';
import { AuthFrame } from './auth-frame';
import { PasswordField } from './password-field';
import { AccountMessages, accountError } from '@/components/account-controls';

export function AccountTokenForm({ invitation = false }: { invitation?: boolean }) {
  const params = useSearchParams();
  const { session, status, user } = useCustomerAuth();
  const [token, setToken] = useState(() => params.get('token') ?? '');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const gate = useRef(false);
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    window.history.replaceState(
      window.history.state,
      '',
      invitation ? '/accept-staff-invitation' : '/account/verify-email-change'
    );
    return () => {
      mounted.current = false;
    };
  }, [invitation]);
  const valid = token.length >= 32 && token.length <= 512;
  const ready = invitation || (status === 'authenticated' && user);
  return (
    <AuthFrame
      audience={invitation ? 'staff' : 'customer'}
      stage="verify"
      title={invitation ? 'Accept your staff invitation' : 'Verify your new email'}
      subtitle={
        invitation
          ? 'Choose a password to activate your staff account.'
          : 'Confirm the new address for your signed-in customer account.'
      }
    >
      <AccountMessages error={error} notice={message} />
      {!done && !valid && (
        <p className="alert alert-warning" role="alert">
          This link is missing or invalid. Request a new link from{' '}
          {invitation ? 'your administrator' : 'your account settings'}.
        </p>
      )}
      {!done && valid && !ready && (
        <div>
          <p>
            Sign in to the account that requested this change in a new tab. Keep this page open,
            then check your session here.
          </p>
          <Link href="/login?next=%2Faccount" target="_blank" rel="noreferrer">
            Open customer sign in
          </Link>{' '}
          <button
            className="btn btn-outline-secondary"
            type="button"
            disabled={busy}
            onClick={() => {
              setBusy(true);
              setError('');
              void session
                .refresh()
                .then(result => {
                  if (!result && mounted.current) {
                    setError('Sign in to your customer account first.');
                  }
                })
                .catch(error => {
                  if (mounted.current) setError(accountError(error));
                })
                .finally(() => {
                  if (mounted.current) setBusy(false);
                });
            }}
          >
            Check my session
          </button>
        </div>
      )}
      {!done && valid && ready && (
        <form
          className="ss-auth-form"
          aria-busy={busy}
          onSubmit={event => {
            event.preventDefault();
            if (gate.current) return;
            if (invitation && password !== confirm) {
              setError('The passwords do not match.');
              return;
            }
            gate.current = true;
            setBusy(true);
            setError('');
            void (async () => {
              try {
                const result = invitation
                  ? accountMessage(
                      await session.request('/auth/staff/invitation/accept', {
                        auth: false,
                        method: 'POST',
                        body: { token, new_password: password, confirm_password: confirm },
                      })
                    )
                  : (await createAccountClient(session.request, user!.id).verifyEmail(token))
                      .message;
                if (!mounted.current) return;
                setMessage(result);
                setDone(true);
                setToken('');
                if (!invitation) void session.refresh().catch(() => {});
              } catch (error) {
                if (mounted.current) setError(accountError(error));
              } finally {
                gate.current = false;
                if (mounted.current) {
                  setPassword('');
                  setConfirm('');
                  setBusy(false);
                }
              }
            })();
          }}
        >
          {invitation ? (
            <>
              <PasswordField
                id="invite-password"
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
                id="invite-confirm"
                label="Confirm password"
                required
                minLength={12}
                maxLength={128}
                autoComplete="new-password"
                disabled={busy}
                value={confirm}
                onChange={event => setConfirm(event.target.value)}
              />
              <p>Use 12–128 characters. The invitation can be accepted once.</p>
            </>
          ) : (
            <p>
              Signed in as {user?.email}. Confirm only if this is the account whose email you want
              to change.
            </p>
          )}
          <button className="ss-auth-primary" type="submit" disabled={busy}>
            {busy ? 'Confirming…' : invitation ? 'Activate staff account' : 'Verify email change'}
          </button>
        </form>
      )}
      <div className="ss-auth-secondary-links">
        <Link href={invitation ? '/manager/login' : '/account'}>
          {invitation ? 'Staff sign in' : 'Account settings'}
        </Link>
      </div>
    </AuthFrame>
  );
}
