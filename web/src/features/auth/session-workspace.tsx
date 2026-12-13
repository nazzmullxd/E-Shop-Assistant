'use client';

import { useCallback, useMemo, useState } from 'react';
import {
  createSessionClient,
  type AccountRequest,
  type AccountSession,
} from '@/features/account/account-client.ts';
import { useResource } from '@/lib/use-resource';
import {
  AccountMessages,
  AccountPager,
  accountDate,
  accountError,
  useAccountAction,
} from '@/components/account-controls';

export function SessionWorkspace({
  request,
  ownerId,
  onCurrentRevoked,
}: {
  request: AccountRequest;
  ownerId: number;
  onCurrentRevoked: () => void;
}) {
  const api = useMemo(() => createSessionClient(request), [request]);
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState('all');
  const [target, setTarget] = useState<AccountSession | 'others' | null>(null);
  const action = useAccountAction(`sessions:${ownerId}`);
  const load = useCallback(() => api.list(page, status), [api, page, status]);
  const resource = useResource({
    scope: `sessions:${ownerId}:${page}:${status}`,
    enabled: true,
    load,
    describeError: accountError,
    retain: false,
  });
  const disabled = action.busy || action.uncertain || resource.loading || Boolean(resource.error);
  const refresh = async () => {
    if (action.busy) return;
    if (await resource.refresh()) {
      action.reconciled();
      setTarget(null);
    }
  };
  return (
    <section className="ss-support-card" aria-labelledby="sessions-heading">
      <div className="ss-support-heading">
        <div>
          <h2 id="sessions-heading">Sign-in sessions</h2>
          <p>Review devices signed in to your account. Network addresses are masked.</p>
        </div>
        <button
          className="btn btn-outline-secondary"
          type="button"
          disabled={action.busy}
          onClick={() => void refresh()}
        >
          Refresh sessions
        </button>
      </div>
      <AccountMessages error={action.error || resource.error} notice={action.notice} />
      <div className="d-flex flex-wrap gap-2 align-items-center">
        <label htmlFor="session-filter">Session status</label>
        <select
          id="session-filter"
          className="form-select"
          value={status}
          disabled={action.busy}
          onChange={event => {
            setStatus(event.target.value);
            setPage(1);
            setTarget(null);
          }}
        >
          {['all', 'active', 'revoked', 'expired'].map(value => (
            <option key={value}>{value}</option>
          ))}
        </select>
        <button
          className="btn btn-outline-danger"
          type="button"
          disabled={disabled}
          onClick={() => setTarget('others')}
        >
          Sign out other devices
        </button>
      </div>
      {resource.loading && <p role="status">Loading sessions…</p>}
      {target && (
        <div className="ss-account-confirm" role="group" aria-labelledby="revoke-heading">
          <h3 id="revoke-heading">
            {target === 'others'
              ? 'Sign out all other devices?'
              : target.is_current
                ? 'Sign out this device?'
                : `Sign out ${target.browser} on ${target.platform}?`}
          </h3>
          <p>
            {target === 'others'
              ? 'This device stays signed in.'
              : target.is_current
                ? 'You will need to sign in again on this device.'
                : 'This device will lose access to your account.'}
          </p>
          <button
            className="btn btn-danger"
            type="button"
            disabled={disabled}
            onClick={() => {
              const selected = target;
              void action.run(
                async () => (selected === 'others' ? api.revokeOthers() : api.revoke(selected.id)),
                result => {
                  setTarget(null);
                  action.setNotice(typeof result === 'string' ? result : 'Session revoked.');
                  if (selected !== 'others' && selected.is_current) onCurrentRevoked();
                  else resource.refresh();
                }
              );
            }}
          >
            {action.busy ? 'Signing out…' : 'Confirm sign out'}
          </button>{' '}
          <button
            className="btn btn-outline-secondary"
            type="button"
            disabled={action.busy}
            onClick={() => setTarget(null)}
          >
            Cancel
          </button>
        </div>
      )}
      {resource.data && (
        <>
          <div
            className="ss-account-table"
            tabIndex={0}
            role="region"
            aria-label="Account session history"
          >
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">Device</th>
                  <th scope="col">Status</th>
                  <th scope="col">Last used</th>
                  <th scope="col">Expires</th>
                  <th scope="col">Action</th>
                </tr>
              </thead>
              <tbody>
                {resource.data.items.map(item => (
                  <tr key={item.id}>
                    <td>
                      <strong>
                        {item.browser} · {item.platform}
                      </strong>
                      {item.is_current && <span> · This device</span>}
                      <br />
                      {item.device_type} · {item.ip_address_masked ?? 'Address unavailable'}
                    </td>
                    <td>{item.status}</td>
                    <td>{accountDate(item.last_used_at)}</td>
                    <td>{accountDate(item.expires_at)}</td>
                    <td>
                      <button
                        className="btn btn-outline-danger"
                        type="button"
                        disabled={disabled || item.status !== 'active'}
                        onClick={() => setTarget(item)}
                      >
                        Sign out
                        <span className="ss-visually-hidden">
                          {' '}
                          {item.browser} on {item.platform}
                        </span>
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!resource.data.items.length && <p>No sessions match this filter.</p>}
          <AccountPager
            pagination={resource.data.pagination}
            busy={action.busy || resource.loading}
            onPage={value => {
              setPage(value);
              setTarget(null);
            }}
          />
        </>
      )}
    </section>
  );
}
