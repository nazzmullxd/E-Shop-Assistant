'use client';

import { useCallback, useMemo, useState } from 'react';
import { useManagerAuth } from '@/features/auth/manager-auth-provider';
import { canManage } from '@/features/workspace/workspace-access.ts';
import {
  createTeamClient,
  STAFF_ROLES,
  type StaffDraft,
  type StaffMember,
  type StaffRole,
} from './team-client.ts';
import { useResource } from '@/lib/use-resource';
import { FormField, SelectField } from '@/components/forms';
import {
  AccountMessages,
  AccountPager,
  accountDate,
  accountError,
  useAccountAction,
} from '@/components/account-controls';

const emptyDraft = (): StaffDraft => ({
  full_name: '',
  username: '',
  email: '',
  phone: '',
  role: 'support',
});
const roleLabel = (role: string) => role.replaceAll('_', ' ');
type StaffAction = { member: StaffMember; kind: 'role' | 'status' | 'resend'; role?: StaffRole };

function TeamPanel() {
  const { user, session, permissions } = useManagerAuth();
  const api = useMemo(() => createTeamClient(session.request), [session]);
  const [filters, setFilters] = useState({ role: '', active: '', query: '' });
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [draft, setDraft] = useState(emptyDraft);
  const [selected, setSelected] = useState<StaffMember | null>(null);
  const [nextRole, setNextRole] = useState<StaffRole>('support');
  const [confirmation, setConfirmation] = useState<StaffAction | null>(null);
  const action = useAccountAction(`team:${user!.id}:${permissions.join('|')}`);
  const load = useCallback(
    () => api.list(page, filters.role, filters.active, filters.query),
    [api, page, filters]
  );
  const resource = useResource({
    scope: `team:${user!.id}:${JSON.stringify(filters)}:${page}`,
    enabled: true,
    load,
    describeError: accountError,
    retain: false,
  });
  const disabled = action.busy || action.uncertain || resource.loading || Boolean(resource.error);
  const refresh = async () => {
    if (await resource.refresh()) {
      setSelected(null);
      setConfirmation(null);
      action.reconciled();
    }
  };
  const closeSelection = () => {
    setSelected(null);
    setConfirmation(null);
  };
  const confirm = () => {
    if (!confirmation || confirmation.member.id === user!.id) return;
    const { member, kind, role } = confirmation;
    void action.run(
      () =>
        kind === 'role'
          ? api.role(member.id, role!)
          : kind === 'status'
            ? api.status(member.id, !member.is_active)
            : api.resend(member.id),
      result => {
        setConfirmation(null);
        setSelected(result.staff);
        setNextRole(result.staff.role);
        action.setNotice(result.message);
        resource.refresh();
      }
    );
  };
  return (
    <section className="ss-support-workspace" aria-labelledby="team-heading">
      <div className="ss-support-heading">
        <div>
          <h1 id="team-heading">Staff accounts</h1>
          <p>
            Invite team members and manage their access. Role changes and deactivation revoke their
            sessions.
          </p>
        </div>
        <button
          className="btn btn-outline-secondary"
          type="button"
          disabled={action.busy}
          onClick={() => void refresh()}
        >
          Refresh staff
        </button>
      </div>
      <AccountMessages error={action.error || resource.error} notice={action.notice} />
      <form
        className="ss-account-filters"
        onSubmit={event => {
          event.preventDefault();
          setFilters(value => ({ ...value, query: query.trim() }));
          setPage(1);
          closeSelection();
        }}
      >
        <FormField
          id="staff-search"
          label="Search staff"
          type="search"
          maxLength={100}
          value={query}
          disabled={action.busy}
          onChange={event => setQuery(event.target.value)}
        />
        <SelectField
          id="staff-role-filter"
          label="Role"
          value={filters.role}
          disabled={action.busy}
          onChange={event => {
            setFilters(value => ({ ...value, role: event.target.value }));
            setPage(1);
            closeSelection();
          }}
        >
          <option value="">All roles</option>
          {STAFF_ROLES.map(role => (
            <option key={role} value={role}>
              {roleLabel(role)}
            </option>
          ))}
        </SelectField>
        <SelectField
          id="staff-active-filter"
          label="Account status"
          value={filters.active}
          disabled={action.busy}
          onChange={event => {
            setFilters(value => ({ ...value, active: event.target.value }));
            setPage(1);
            closeSelection();
          }}
        >
          <option value="">All accounts</option>
          <option value="true">Active</option>
          <option value="false">Inactive / pending</option>
        </SelectField>
        <button className="btn btn-outline-primary" type="submit" disabled={action.busy}>
          Apply search
        </button>
      </form>
      {resource.loading && <p role="status">Loading staff accounts…</p>}
      {resource.data && (
        <>
          <div className="ss-account-table" tabIndex={0} role="region" aria-label="Staff accounts">
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">Name</th>
                  <th scope="col">Role</th>
                  <th scope="col">Status</th>
                  <th scope="col">Action</th>
                </tr>
              </thead>
              <tbody>
                {resource.data.items.map(member => (
                  <tr key={member.id}>
                    <td>
                      <strong>{member.full_name}</strong>
                      {member.id === user!.id && ' · You'}
                      <br />
                      {member.username} · {member.email}
                    </td>
                    <td>{roleLabel(member.role)}</td>
                    <td>
                      {member.is_active
                        ? 'Active'
                        : member.email_verified_at
                          ? 'Inactive'
                          : 'Awaiting invitation acceptance'}
                    </td>
                    <td>
                      <button
                        className="btn btn-outline-primary"
                        type="button"
                        disabled={disabled}
                        onClick={() => {
                          setSelected(member);
                          setNextRole(member.role);
                          setConfirmation(null);
                        }}
                      >
                        Manage<span className="ss-visually-hidden"> {member.full_name}</span>
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!resource.data.items.length && <p>No staff accounts match these filters.</p>}
          <AccountPager
            pagination={resource.data.pagination}
            busy={action.busy || resource.loading}
            onPage={value => {
              setPage(value);
              closeSelection();
            }}
          />
        </>
      )}
      <div className="ss-support-columns">
        <section className="ss-support-card" aria-labelledby="invite-heading">
          <h2 id="invite-heading">Invite a staff member</h2>
          <p>
            An email invitation lets the staff member set their own password. Email delivery must be
            configured.
          </p>
          <form
            className="ss-account-form"
            aria-busy={action.busy}
            onSubmit={event => {
              event.preventDefault();
              void action.run(
                () => api.invite(draft),
                result => {
                  setDraft(emptyDraft());
                  closeSelection();
                  setPage(1);
                  resource.refresh();
                  action.setNotice(result.message);
                }
              );
            }}
          >
            <FormField
              id="invite-name"
              label="Full name"
              required
              maxLength={150}
              disabled={disabled}
              value={draft.full_name}
              onChange={event => setDraft(value => ({ ...value, full_name: event.target.value }))}
            />
            <FormField
              id="invite-username"
              label="Staff username"
              required
              minLength={3}
              maxLength={64}
              pattern="[A-Za-z0-9][A-Za-z0-9._\-]{2,63}"
              hint="3–64 letters, numbers, dots, underscores or hyphens."
              autoComplete="off"
              disabled={disabled}
              value={draft.username}
              onChange={event => setDraft(value => ({ ...value, username: event.target.value }))}
            />
            <FormField
              id="invite-email"
              label="Email address"
              type="email"
              required
              maxLength={254}
              disabled={disabled}
              value={draft.email}
              onChange={event => setDraft(value => ({ ...value, email: event.target.value }))}
            />
            <FormField
              id="invite-phone"
              label="Phone (optional)"
              type="tel"
              maxLength={30}
              disabled={disabled}
              value={draft.phone}
              onChange={event => setDraft(value => ({ ...value, phone: event.target.value }))}
            />
            <SelectField
              id="invite-role"
              label="Role"
              value={draft.role}
              disabled={disabled}
              onChange={event =>
                setDraft(value => ({ ...value, role: event.target.value as StaffRole }))
              }
            >
              {STAFF_ROLES.map(role => (
                <option key={role} value={role}>
                  {roleLabel(role)}
                </option>
              ))}
            </SelectField>
            <button className="btn btn-primary" type="submit" disabled={disabled}>
              {action.busy ? 'Submitting…' : 'Create account and send invitation'}
            </button>
          </form>
        </section>
        <section className="ss-support-card" aria-labelledby="staff-detail-heading">
          <h2 id="staff-detail-heading">Manage staff access</h2>
          {!selected ? (
            <p>Select a staff account above.</p>
          ) : (
            <>
              <h3>{selected.full_name}</h3>
              <p>
                {selected.email} · Joined {accountDate(selected.created_at)}
              </p>
              {selected.id === user!.id ? (
                <p>You cannot change your own role or account status here.</p>
              ) : (
                <>
                  <SelectField
                    id="staff-new-role"
                    label="New role"
                    value={nextRole}
                    disabled={disabled}
                    onChange={event => {
                      setNextRole(event.target.value as StaffRole);
                      setConfirmation(null);
                    }}
                  >
                    {STAFF_ROLES.map(role => (
                      <option key={role} value={role}>
                        {roleLabel(role)}
                      </option>
                    ))}
                  </SelectField>
                  <div className="d-flex flex-wrap gap-2">
                    <button
                      className="btn btn-outline-primary"
                      type="button"
                      disabled={disabled || nextRole === selected.role}
                      onClick={() =>
                        setConfirmation({ kind: 'role', member: selected, role: nextRole })
                      }
                    >
                      Change role
                    </button>
                    {(selected.is_active || selected.email_verified_at) && (
                      <button
                        className="btn btn-outline-danger"
                        type="button"
                        disabled={disabled}
                        onClick={() => setConfirmation({ kind: 'status', member: selected })}
                      >
                        {selected.is_active ? 'Deactivate account' : 'Reactivate account'}
                      </button>
                    )}
                    {!selected.is_active && !selected.email_verified_at && (
                      <>
                        <button
                          className="btn btn-outline-primary"
                          type="button"
                          disabled={disabled}
                          onClick={() => setConfirmation({ kind: 'resend', member: selected })}
                        >
                          Resend invitation
                        </button>
                        <button
                          className="btn btn-outline-danger"
                          type="button"
                          disabled={disabled}
                          onClick={() => setConfirmation({ kind: 'status', member: selected })}
                        >
                          Cancel pending invitation
                        </button>
                      </>
                    )}
                  </div>
                </>
              )}
              <p>
                The final active super administrator cannot be demoted or deactivated. Pending staff
                must accept their invitation to activate access.
              </p>
            </>
          )}
          {confirmation && (
            <div
              className="ss-account-confirm"
              role="group"
              aria-labelledby="staff-confirm-heading"
            >
              <h3 id="staff-confirm-heading">
                Confirm{' '}
                {confirmation.kind === 'role'
                  ? `role change to ${roleLabel(confirmation.role!)}`
                  : confirmation.kind === 'resend'
                    ? 'a replacement invitation'
                    : confirmation.member.is_active
                      ? 'account deactivation'
                      : confirmation.member.email_verified_at
                        ? 'account reactivation'
                        : 'invitation cancellation'}
              </h3>
              <p>
                Account: {confirmation.member.full_name}.{' '}
                {confirmation.kind === 'resend'
                  ? 'The previous invitation link will stop working.'
                  : 'The server checks your authority and account safeguards before applying this change.'}
              </p>
              <button
                className="btn btn-danger"
                type="button"
                disabled={disabled}
                onClick={confirm}
              >
                Confirm change
              </button>{' '}
              <button
                className="btn btn-outline-secondary"
                type="button"
                disabled={action.busy}
                onClick={() => setConfirmation(null)}
              >
                Cancel
              </button>
            </div>
          )}
        </section>
      </div>
    </section>
  );
}
export function TeamWorkspace() {
  const { user, permissions } = useManagerAuth();
  if (user?.role !== 'super_admin' || !canManage(user, permissions, 'team.manage')) {
    return <p role="alert">Staff administration requires super administrator access.</p>;
  }
  return <TeamPanel key={`${user.id}:${permissions.join('|')}`} />;
}
