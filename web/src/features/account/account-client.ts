import type { RequestOptions } from '../auth/session-transport.ts';
import {
  isRecord,
  isString,
  isNullableString,
  isPositiveId,
  isTimestamp,
  isPagination,
  isConsistentPage,
  readData,
  type Pagination,
} from '../../lib/wire-validation.ts';

export type AccountRequest = (path: string, options?: RequestOptions) => Promise<unknown>;
export type Profile = {
  id: number;
  full_name: string;
  email: string | null;
  phone: string | null;
  email_verified_at: string | null;
  phone_verified_at: string | null;
  created_at: string;
  updated_at: string;
};
export type AccountSession = {
  id: number;
  created_at: string;
  last_used_at: string | null;
  expires_at: string;
  revoked_at: string | null;
  status: 'active' | 'revoked' | 'expired';
  is_current: boolean;
  browser: string;
  platform: string;
  device_type: string;
  ip_address_masked: string | null;
};
export type AccountPage<T> = { items: T[]; pagination: Pagination };
export function invalidAccountResponse(): never {
  throw new TypeError('The account response could not be confirmed.');
}
const nullableTime = (value: unknown) => value === null || isTimestamp(value);
export function accountMessage(raw: unknown): string {
  const data = readData(raw);
  if (!isRecord(data) || !isString(data.message) || !data.message.trim()) invalidAccountResponse();
  return data.message;
}
export function checkedAccountPage<T>(raw: unknown, parse: (row: unknown) => T): AccountPage<T> {
  const data = readData(raw);
  if (
    !isRecord(data) ||
    !Array.isArray(data.items) ||
    !isPagination(data.pagination) ||
    !isConsistentPage({ data: data.items, pagination: data.pagination }) ||
    data.items.length > data.pagination.total_items
  ) {
    invalidAccountResponse();
  }
  return { items: data.items.map(parse), pagination: data.pagination };
}
export function checkedProfile(raw: unknown): Profile {
  if (
    !isRecord(raw) ||
    !isPositiveId(raw.id) ||
    !isString(raw.full_name) ||
    !raw.full_name.trim() ||
    !isNullableString(raw.email) ||
    !isNullableString(raw.phone) ||
    !nullableTime(raw.email_verified_at) ||
    !nullableTime(raw.phone_verified_at) ||
    !isTimestamp(raw.created_at) ||
    !isTimestamp(raw.updated_at)
  ) {
    invalidAccountResponse();
  }
  return {
    id: raw.id,
    full_name: raw.full_name,
    email: raw.email,
    phone: raw.phone,
    email_verified_at: raw.email_verified_at as string | null,
    phone_verified_at: raw.phone_verified_at as string | null,
    created_at: raw.created_at,
    updated_at: raw.updated_at,
  };
}
function checkedSession(raw: unknown): AccountSession {
  if (
    !isRecord(raw) ||
    !isPositiveId(raw.id) ||
    !isTimestamp(raw.created_at) ||
    !isTimestamp(raw.expires_at) ||
    !nullableTime(raw.last_used_at) ||
    !nullableTime(raw.revoked_at) ||
    !['active', 'revoked', 'expired'].includes(raw.status as string) ||
    typeof raw.is_current !== 'boolean' ||
    !isString(raw.browser) ||
    !isString(raw.platform) ||
    !['desktop', 'mobile', 'tablet', 'unknown'].includes(raw.device_type as string) ||
    !isNullableString(raw.ip_address_masked)
  ) {
    invalidAccountResponse();
  }
  return {
    id: raw.id,
    created_at: raw.created_at,
    expires_at: raw.expires_at,
    last_used_at: raw.last_used_at as string | null,
    revoked_at: raw.revoked_at as string | null,
    status: raw.status as AccountSession['status'],
    is_current: raw.is_current,
    browser: raw.browser,
    platform: raw.platform,
    device_type: raw.device_type as string,
    ip_address_masked: raw.ip_address_masked,
  };
}
export function createAccountClient(request: AccountRequest, ownerId: number) {
  if (!isPositiveId(ownerId)) invalidAccountResponse();
  const owned = (value: unknown) => {
    const profile = checkedProfile(value);
    if (profile.id !== ownerId) invalidAccountResponse();
    return profile;
  };
  return {
    async profile() {
      return owned(readData(await request('/customers/me')));
    },
    async save(fullName: string, phone: string) {
      const name = fullName.trim();
      if (!name || name.length > 150 || phone.length > 30) {
        throw new TypeError('Check the name and phone number.');
      }
      return owned(
        readData(
          await request('/customers/me', {
            method: 'PATCH',
            body: { full_name: name, phone: phone.trim() || null },
          })
        )
      );
    },
    async changeEmail(email: string, password: string) {
      if (!email.trim() || email.length > 254 || !password || password.length > 1024) {
        throw new TypeError('Enter your new email and current password.');
      }
      return accountMessage(
        await request('/customers/me/email-change', {
          method: 'POST',
          body: { new_email: email.trim(), current_password: password },
        })
      );
    },
    async verifyEmail(token: string) {
      if (token.length < 32 || token.length > 512) {
        throw new TypeError('This verification link is invalid.');
      }
      const raw = await request('/customers/me/email-change/verify', {
        method: 'POST',
        body: { token },
      });
      const data = readData(raw);
      if (!isRecord(data)) invalidAccountResponse();
      return { message: accountMessage(raw), profile: owned(data.profile) };
    },
  };
}
export function createSessionClient(request: AccountRequest) {
  return {
    async list(page = 1, status = 'all') {
      if (
        !isPositiveId(page) ||
        page > 100000 ||
        !['all', 'active', 'revoked', 'expired'].includes(status)
      ) {
        invalidAccountResponse();
      }
      return checkedAccountPage(
        await request(`/auth/sessions?page=${page}&page_size=20&status=${status}`),
        checkedSession
      );
    },
    async revoke(id: number) {
      if (!isPositiveId(id)) invalidAccountResponse();
      const result = await request(`/auth/sessions/${id}`, { method: 'DELETE' });
      if (result !== null) invalidAccountResponse();
    },
    async revokeOthers() {
      const result = await request('/auth/sessions/revoke-others', { method: 'POST' });
      return accountMessage(result);
    },
  };
}
