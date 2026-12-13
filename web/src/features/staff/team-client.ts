import type { AccountRequest } from '../account/account-client.ts';
import {
  accountMessage,
  checkedAccountPage,
  invalidAccountResponse,
} from '../account/account-client.ts';
import {
  isRecord,
  isString,
  isNullableString,
  isPositiveId,
  isTimestamp,
  readData,
} from '../../lib/wire-validation.ts';

export const STAFF_ROLES = ['support', 'inventory', 'manager', 'super_admin'] as const;
export type StaffRole = (typeof STAFF_ROLES)[number];
export type StaffMember = {
  id: number;
  full_name: string;
  username: string | null;
  email: string | null;
  phone: string | null;
  role: StaffRole;
  is_active: boolean;
  email_verified_at: string | null;
  created_at: string;
  updated_at: string;
};
export type StaffDraft = {
  full_name: string;
  username: string;
  email: string;
  phone: string;
  role: StaffRole;
};
function staff(raw: unknown): StaffMember {
  if (
    !isRecord(raw) ||
    !isPositiveId(raw.id) ||
    !isString(raw.full_name) ||
    !isNullableString(raw.username) ||
    !isNullableString(raw.email) ||
    !isNullableString(raw.phone) ||
    !STAFF_ROLES.includes(raw.role as StaffRole) ||
    typeof raw.is_active !== 'boolean' ||
    !(raw.email_verified_at === null || isTimestamp(raw.email_verified_at)) ||
    !isTimestamp(raw.created_at) ||
    !isTimestamp(raw.updated_at)
  ) {
    invalidAccountResponse();
  }
  return {
    id: raw.id,
    full_name: raw.full_name,
    username: raw.username,
    email: raw.email,
    phone: raw.phone,
    role: raw.role as StaffRole,
    is_active: raw.is_active,
    email_verified_at: raw.email_verified_at,
    created_at: raw.created_at,
    updated_at: raw.updated_at,
  };
}
export function createTeamClient(request: AccountRequest) {
  async function mutate(path: string, method: string, body?: unknown, expectedId?: number) {
    const raw = await request(path, { method, ...(body === undefined ? {} : { body }) });
    const data = readData(raw);
    if (!isRecord(data)) invalidAccountResponse();
    const member = staff(data.staff);
    if (expectedId !== undefined && member.id !== expectedId) invalidAccountResponse();
    return { staff: member, message: accountMessage(raw) };
  }
  const idPath = (id: number) => {
    if (!isPositiveId(id)) invalidAccountResponse();
    return `/admin/staff/${id}`;
  };
  return {
    async list(page = 1, role = '', active = '', query = '') {
      if (
        !isPositiveId(page) ||
        page > 100000 ||
        (role && !STAFF_ROLES.includes(role as StaffRole)) ||
        !['', 'true', 'false'].includes(active) ||
        query.length > 100
      ) {
        invalidAccountResponse();
      }
      const params = new URLSearchParams({ page: String(page), page_size: '20' });
      if (role) params.set('role', role);
      if (active) params.set('is_active', active);
      if (query.trim()) params.set('q', query.trim());
      return checkedAccountPage(
        await request('/admin/staff?' + params.toString().replaceAll('+', '%20')),
        staff
      );
    },
    async invite(draft: StaffDraft) {
      if (
        !draft.full_name.trim() ||
        draft.full_name.length > 150 ||
        !/^[A-Za-z0-9][A-Za-z0-9._-]{2,63}$/.test(draft.username.trim()) ||
        !draft.email.trim() ||
        draft.email.length > 254 ||
        draft.phone.length > 30 ||
        !STAFF_ROLES.includes(draft.role)
      ) {
        throw new TypeError('Check the staff name, username, email and role.');
      }
      return mutate('/admin/staff', 'POST', {
        full_name: draft.full_name.trim(),
        username: draft.username.trim(),
        email: draft.email.trim(),
        phone: draft.phone.trim() || null,
        role: draft.role,
      });
    },
    role(id: number, role: StaffRole) {
      if (!STAFF_ROLES.includes(role)) invalidAccountResponse();
      return mutate(idPath(id) + '/role', 'PATCH', { role }, id);
    },
    status(id: number, isActive: boolean) {
      if (typeof isActive !== 'boolean') invalidAccountResponse();
      return mutate(idPath(id) + '/status', 'PATCH', { is_active: isActive }, id);
    },
    resend(id: number) {
      return mutate(idPath(id) + '/resend-invitation', 'POST', undefined, id);
    },
  };
}
export type AuthEvent = {
  id: number;
  actor_user_id: number | null;
  action: string;
  session_id: string | null;
  ip_address_masked: string | null;
  created_at: string;
};
export function createAuthEventsClient(request: AccountRequest) {
  return {
    async list(page = 1, action = '', actor = '', fromDate = '', toDate = '') {
      if (
        !isPositiveId(page) ||
        page > 100000 ||
        (action && (!action.startsWith('auth.') || action.length > 100)) ||
        (actor && !/^[1-9]\d{0,14}$/.test(actor))
      ) {
        throw new TypeError('Check the event filters.');
      }
      if (
        (fromDate && !isTimestamp(fromDate)) ||
        (toDate && !isTimestamp(toDate)) ||
        (fromDate && toDate && Date.parse(fromDate) >= Date.parse(toDate))
      ) {
        throw new TypeError('The start time must be before the end time.');
      }
      const params = new URLSearchParams({ page: String(page), page_size: '25' });
      if (action) params.set('action', action);
      if (actor) params.set('actor_user_id', actor);
      if (fromDate) params.set('from_date', fromDate);
      if (toDate) params.set('to_date', toDate);
      return checkedAccountPage(
        await request('/admin/auth-events?' + params.toString().replaceAll('+', '%20')),
        (raw): AuthEvent => {
          if (
            !isRecord(raw) ||
            !isPositiveId(raw.id) ||
            !(raw.actor_user_id === null || isPositiveId(raw.actor_user_id)) ||
            !isString(raw.action) ||
            !raw.action.startsWith('auth.') ||
            !isNullableString(raw.session_id) ||
            !isNullableString(raw.ip_address_masked) ||
            !isTimestamp(raw.created_at)
          ) {
            invalidAccountResponse();
          }
          return {
            id: raw.id,
            actor_user_id: raw.actor_user_id,
            action: raw.action,
            session_id: raw.session_id,
            ip_address_masked: raw.ip_address_masked,
            created_at: raw.created_at,
          };
        }
      );
    },
  };
}
