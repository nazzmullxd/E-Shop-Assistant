'use client';
import { useCallback, useMemo, useState } from 'react';
import { useManagerAuth } from '@/features/auth/manager-auth-provider';
import { canManage } from '@/features/workspace/workspace-access.ts';
import { createAuthEventsClient } from './team-client.ts';
import { useResource } from '@/lib/use-resource';
import { FormField } from '@/components/forms';
import {
  AccountMessages,
  AccountPager,
  accountDate,
  accountError,
} from '@/components/account-controls';

function EventsPanel() {
  const { user, session } = useManagerAuth();
  const api = useMemo(() => createAuthEventsClient(session.request), [session]);
  const [page, setPage] = useState(1);
  const [action, setAction] = useState('');
  const [actor, setActor] = useState('');
  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');
  const [filters, setFilters] = useState({ action: '', actor: '', fromDate: '', toDate: '' });
  const load = useCallback(
    () => api.list(page, filters.action, filters.actor, filters.fromDate, filters.toDate),
    [api, page, filters]
  );
  const resource = useResource({
    scope: `auth-events:${user!.id}:${page}:${JSON.stringify(filters)}`,
    enabled: true,
    load,
    describeError: accountError,
    retain: false,
  });
  return (
    <section className="ss-support-card" aria-labelledby="events-heading">
      <div className="ss-support-heading">
        <div>
          <h1 id="events-heading">Authentication events</h1>
          <p>
            Review account security activity. Network addresses are masked and credentials are
            excluded.
          </p>
        </div>
        <button className="btn btn-outline-secondary" type="button" onClick={resource.refresh}>
          Refresh events
        </button>
      </div>
      <form
        className="ss-account-filters"
        onSubmit={event => {
          event.preventDefault();
          setFilters({
            action: action.trim(),
            actor: actor.trim(),
            fromDate: fromDate ? new Date(fromDate).toISOString() : '',
            toDate: toDate ? new Date(toDate).toISOString() : '',
          });
          setPage(1);
        }}
      >
        <FormField
          id="event-action"
          label="Event action (optional)"
          maxLength={100}
          pattern="auth\..*"
          hint="For example, auth.login.success. Leave empty for all actions."
          value={action}
          onChange={event => setAction(event.target.value)}
        />
        <FormField
          id="event-actor"
          label="Actor account ID (optional)"
          inputMode="numeric"
          pattern="[1-9][0-9]*"
          maxLength={15}
          value={actor}
          onChange={event => setActor(event.target.value)}
        />
        <FormField
          id="event-from"
          label="From (local time, optional)"
          type="datetime-local"
          value={fromDate}
          onChange={event => setFromDate(event.target.value)}
        />
        <FormField
          id="event-to"
          label="Until (local time, optional)"
          type="datetime-local"
          value={toDate}
          onChange={event => setToDate(event.target.value)}
        />
        <button className="btn btn-outline-primary" type="submit">
          Apply filters
        </button>
      </form>
      <AccountMessages error={resource.error} />
      {resource.loading && <p role="status">Loading authentication events…</p>}
      {resource.data && (
        <>
          <div
            className="ss-account-table"
            tabIndex={0}
            role="region"
            aria-label="Authentication event history"
          >
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">Time</th>
                  <th scope="col">Action</th>
                  <th scope="col">Actor ID</th>
                  <th scope="col">Session ID</th>
                  <th scope="col">Network</th>
                </tr>
              </thead>
              <tbody>
                {resource.data.items.map(item => (
                  <tr key={item.id}>
                    <td>{accountDate(item.created_at)}</td>
                    <td>{item.action}</td>
                    <td>{item.actor_user_id ?? 'Not recorded'}</td>
                    <td>{item.session_id ?? 'Not recorded'}</td>
                    <td>{item.ip_address_masked ?? 'Not recorded'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!resource.data.items.length && <p>No events match these filters.</p>}
          <AccountPager
            pagination={resource.data.pagination}
            busy={resource.loading}
            onPage={setPage}
          />
        </>
      )}
    </section>
  );
}
export function AuthEvents() {
  const { user, permissions } = useManagerAuth();
  if (user?.role !== 'super_admin' || !canManage(user, permissions, 'auth_audit.read')) {
    return <p role="alert">Authentication history requires super administrator access.</p>;
  }
  return <EventsPanel key={`${user.id}:${permissions.join('|')}`} />;
}
