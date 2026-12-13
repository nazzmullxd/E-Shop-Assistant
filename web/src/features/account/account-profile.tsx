'use client';

import Link from 'next/link';
import { useCallback, useMemo, useState } from 'react';
import { useCustomerAuth } from '@/features/auth/auth-provider';
import { createAccountClient, type Profile } from './account-client.ts';
import { useResource } from '@/lib/use-resource';
import { CustomerAccountLayout } from './customer-account-layout';
import { FormField } from '@/components/forms';
import { PasswordField } from '@/features/auth/password-field';
import {
  AccountMessages,
  accountError,
  accountDate,
  useAccountAction,
} from '@/components/account-controls';

type Client = ReturnType<typeof createAccountClient>;
function ProfileEditor({
  profile,
  api,
  refreshIdentity,
}: {
  profile: Profile;
  api: Client;
  refreshIdentity: () => void;
}) {
  const [name, setName] = useState(profile.full_name);
  const [phone, setPhone] = useState(profile.phone ?? '');
  const [current, setCurrent] = useState(profile);
  const action = useAccountAction(`profile:${profile.id}`);
  const refresh = async () => {
    try {
      const result = await api.profile();
      setCurrent(result);
      setName(result.full_name);
      setPhone(result.phone ?? '');
      action.reconciled();
    } catch (error) {
      action.setNotice(accountError(error));
    }
  };
  return (
    <section className="ss-support-card" aria-labelledby="profile-heading">
      <h2 id="profile-heading">Contact details</h2>
      <AccountMessages error={action.error} notice={action.notice} />
      <form
        className="ss-account-form"
        aria-busy={action.busy}
        onSubmit={event => {
          event.preventDefault();
          void action.run(
            () => api.save(name, phone),
            result => {
              setCurrent(result);
              setName(result.full_name);
              setPhone(result.phone ?? '');
              action.setNotice('Your profile was saved.');
              refreshIdentity();
            }
          );
        }}
      >
        <FormField
          id="profile-name"
          label="Full name"
          autoComplete="name"
          required
          maxLength={150}
          value={name}
          disabled={action.busy || action.uncertain}
          onChange={event => setName(event.target.value)}
        />
        <FormField
          id="profile-phone"
          label="Phone number"
          type="tel"
          autoComplete="tel"
          maxLength={30}
          hint="Leave empty to remove your phone number. A change clears its verification status."
          value={phone}
          disabled={action.busy || action.uncertain}
          onChange={event => setPhone(event.target.value)}
        />
        <p>
          Email: {current.email ?? 'Not set'} ·{' '}
          {current.email_verified_at ? 'Verified' : 'Unverified'}
        </p>
        <p>
          Phone: {current.phone_verified_at ? 'Verified' : 'Unverified'} · Joined{' '}
          {accountDate(current.created_at)}
        </p>
        <div className="d-flex flex-wrap gap-2">
          <button
            className="btn btn-primary"
            disabled={action.busy || action.uncertain}
            type="submit"
          >
            {action.busy ? 'Saving…' : 'Save profile'}
          </button>
          <button
            className="btn btn-outline-secondary"
            type="button"
            disabled={action.busy}
            onClick={() => void refresh()}
          >
            Reload saved details
          </button>
        </div>
      </form>
    </section>
  );
}
function EmailChange({ api, ownerId }: { api: Client; ownerId: number }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [sent, setSent] = useState(false);
  const action = useAccountAction(`email:${ownerId}`);
  return (
    <section className="ss-support-card" aria-labelledby="change-email-heading">
      <h2 id="change-email-heading">Change email address</h2>
      <p>
        Your current email stays active until you verify the new address. Verification signs out
        your other sessions.
      </p>
      <AccountMessages error={action.error} notice={action.notice} />
      {action.uncertain && (
        <p>
          Check your new inbox for the verification link. Return to this page later if you need a
          new request.
        </p>
      )}
      {!sent && (
        <form
          className="ss-account-form"
          aria-busy={action.busy}
          onSubmit={event => {
            event.preventDefault();
            void action
              .run(
                () => api.changeEmail(email, password),
                message => {
                  setPassword('');
                  setSent(true);
                  action.setNotice(message);
                }
              )
              .finally(() => setPassword(''));
          }}
        >
          <FormField
            id="new-email"
            label="New email address"
            type="email"
            autoComplete="email"
            required
            maxLength={254}
            value={email}
            disabled={action.busy || action.uncertain}
            onChange={event => setEmail(event.target.value)}
          />
          <PasswordField
            id="email-current-password"
            label="Current password"
            autoComplete="current-password"
            required
            maxLength={1024}
            value={password}
            disabled={action.busy || action.uncertain}
            onChange={event => setPassword(event.target.value)}
          />
          <button
            className="btn btn-primary"
            type="submit"
            disabled={action.busy || action.uncertain}
          >
            {action.busy ? 'Requesting…' : 'Send verification link'}
          </button>
        </form>
      )}
    </section>
  );
}
export function AccountProfile() {
  const { session, user } = useCustomerAuth();
  const api = useMemo(() => createAccountClient(session.request, user!.id), [session, user]);
  const load = useCallback(() => api.profile(), [api]);
  const resource = useResource({
    scope: `profile:${user?.id}`,
    enabled: Boolean(user),
    load,
    describeError: accountError,
  });
  return (
    <CustomerAccountLayout
      title="My account"
      description="Manage your contact information and account security."
      active="account"
    >
      <p>
        <Link href="/account/security">Review sign-in sessions</Link> ·{' '}
        <Link href="/forgot-password">Reset your password</Link>
      </p>
      <AccountMessages error={resource.error} />
      {resource.loading && <p role="status">Loading your profile…</p>}
      {!resource.data && !resource.loading && (
        <button className="btn btn-outline-secondary" type="button" onClick={resource.refresh}>
          Retry profile
        </button>
      )}
      {resource.data && (
        <div className="ss-support-columns ss-profile-columns">
          <ProfileEditor
            key={user?.id}
            profile={resource.data}
            api={api}
            refreshIdentity={() => {
              void session.refresh().catch(() => {});
            }}
          />
          <EmailChange key={`email:${user?.id}`} api={api} ownerId={user!.id} />
        </div>
      )}
    </CustomerAccountLayout>
  );
}
