import {
  ApiError,
  createTransport,
  createAuthenticatedRequest,
  isIdentity,
  type StaffRequestOptions,
} from './session-transport.ts';
import { isRecord, isString, readData } from '../../lib/wire-validation.ts';
import type { ManagerIdentity } from '../workspace/workspace-access.ts';
import { isManagerRole, normalizePermissions, PERMISSIONS } from '../workspace/workspace-access.ts';

export type ManagerStatus =
  | 'checking'
  | 'authenticated'
  | 'guest'
  | 'wrong_role'
  | 'forbidden'
  | 'unavailable';
export type ManagerSnapshot = {
  user: ManagerIdentity | null;
  permissions: string[];
  status: ManagerStatus;
};
export interface ManagerSession {
  snapshot(): ManagerSnapshot;
  subscribe(fn: () => void): () => void;
  bootstrap(): Promise<ManagerIdentity | null>;
  refresh(): Promise<ManagerIdentity | null>;
  login(username: string, password: string): Promise<ManagerIdentity>;
  revalidate(): Promise<ManagerIdentity | null>;
  request(path: string, options?: StaffRequestOptions): Promise<unknown>;
  logout(): Promise<unknown>;
}

// Standalone staff session; the backend owns the single origin-wide HttpOnly refresh cookie.
// Never persist access tokens or user permissions to browser storage.

function isStaff(value: unknown): value is ManagerIdentity {
  return isIdentity(value) && isManagerRole(value.role);
}
function assertStaff(candidate: unknown) {
  if (
    !isRecord(candidate) ||
    !isStaff(candidate.user) ||
    !isString(candidate.access_token) ||
    !candidate.access_token
  ) {
    throw new ApiError('Use an authorized staff account to sign in.', {
      status: 403,
      code: 'MANAGER_ONLY',
    });
  }
  return { declared: candidate.user, accessToken: candidate.access_token };
}
export function createManagerSession(
  fetchImpl: typeof fetch = (...args) => fetch(...args)
): ManagerSession {
  let token: string | null = null;
  let user: ManagerIdentity | null = null;
  let permissions: string[] = [];
  let status: ManagerStatus = 'checking';
  let generation = 0;
  let refreshFlight: Promise<ManagerIdentity | null> | null = null;
  let bootstrapFlight: Promise<ManagerIdentity | null> | null = null;
  const listeners = new Set<() => void>();
  const snapshot = () => ({ user, permissions: [...permissions], status });
  const emit = () => {
    for (const fn of listeners) fn();
  };
  const update = (
    nextToken: string | null,
    nextUser: ManagerIdentity | null,
    nextPermissions: string[],
    nextStatus: ManagerStatus
  ) => {
    token = nextToken;
    user = nextUser;
    permissions = nextPermissions;
    status = nextStatus;
    emit();
  };
  const subscribe = (fn: () => void) => {
    listeners.add(fn);
    return () => listeners.delete(fn);
  };
  const raw = createTransport(fetchImpl, true);
  async function identity(candidate: unknown) {
    const { declared, accessToken } = assertStaff(candidate);
    const [me, perms] = await Promise.all([
      raw('/auth/me', { accessToken }),
      raw('/auth/permissions', { accessToken }),
    ]);
    const actual = readData(me);
    const rights = readData(perms);
    if (
      !isStaff(actual) ||
      actual.id !== declared.id ||
      actual.role !== declared.role ||
      !isRecord(rights) ||
      rights.role !== actual.role
    ) {
      throw new ApiError('Staff session identity changed.', {
        status: 403,
        code: 'MANAGER_ONLY',
      });
    }
    const allowed = normalizePermissions(rights.permissions);
    if (!allowed || !allowed.includes(PERMISSIONS.catalog)) {
      throw new ApiError('This account lacks permission to open the manager workspace.', {
        status: 403,
        code: 'MANAGER_FORBIDDEN',
      });
    }
    return { actual, allowed, accessToken };
  }
  function failure(error: unknown, epoch: number) {
    if (epoch !== generation) return;
    if (user) generation++; // Invalidate outstanding requests when the identity is lost.
    if (
      error instanceof ApiError &&
      (error.status === 401 ||
        error.status === 403 ||
        error.code === 'MANAGER_ONLY' ||
        error.code === 'MANAGER_FORBIDDEN')
    ) {
      update(
        null,
        null,
        [],
        error.code === 'MANAGER_ONLY'
          ? 'wrong_role'
          : error.status === 403 || error.code === 'MANAGER_FORBIDDEN'
            ? 'forbidden'
            : 'guest'
      );
    } else {
      update(null, null, [], 'unavailable');
    }
  }
  async function refresh() {
    if (refreshFlight) return refreshFlight;
    const epoch = generation;
    refreshFlight = (async () => {
      try {
        const result = await raw('/auth/refresh', { method: 'POST' });
        const { actual, allowed, accessToken } = await identity(readData(result));
        if (epoch !== generation) return null;
        if (user && (user.id !== actual.id || user.role !== actual.role)) generation++;
        update(accessToken, actual, allowed, 'authenticated');
        return actual;
      } catch (error) {
        if (epoch !== generation) return null;
        failure(error, epoch);
        if (
          error instanceof ApiError &&
          (error.status === 401 ||
            error.status === 403 ||
            error.code === 'MANAGER_ONLY' ||
            error.code === 'MANAGER_FORBIDDEN')
        ) {
          return null;
        }
        throw error;
      }
    })().finally(() => {
      refreshFlight = null;
    });
    return refreshFlight;
  }
  async function bootstrap() {
    if (bootstrapFlight) return bootstrapFlight;
    if (status === 'authenticated') return user;
    update(null, null, [], 'checking');
    bootstrapFlight = refresh().finally(() => {
      bootstrapFlight = null;
    });
    return bootstrapFlight;
  }
  async function login(username: string, password: string) {
    const epoch = ++generation;
    update(null, null, [], 'checking');
    try {
      const result = await raw('/auth/staff/login', {
        method: 'POST',
        body: { username: username.trim(), password },
      });
      const { actual, allowed, accessToken } = await identity(readData(result));
      if (epoch !== generation) {
        throw new ApiError('Login was cancelled.', {
          status: 401,
          code: 'SESSION_CHANGED',
        });
      }
      update(accessToken, actual, allowed, 'authenticated');
      return actual;
    } catch (error) {
      failure(error, epoch);
      throw error;
    }
  }
  async function revalidate() {
    if (status !== 'authenticated' || !token) return null;
    const epoch = generation;
    const current = token;
    const currentUser = user;
    try {
      const { actual, allowed } = await identity({
        user: currentUser,
        access_token: current,
      });
      if (epoch !== generation || current !== token) return null;
      update(current, actual, allowed, 'authenticated');
      return actual;
    } catch (error) {
      if (epoch !== generation || current !== token) return null;
      if (error instanceof ApiError && error.status === 401) {
        // An expired access token may still have a valid HttpOnly refresh cookie.
        return refresh();
      }
      failure(error, epoch);
      throw error;
    }
  }
  const request = createAuthenticatedRequest(raw, {
    token: () => token,
    epoch: () => generation,
    refresh,
    onForbidden: revalidate,
    staff: true,
    clear: () => {
      generation++;
      update(null, null, [], 'guest');
    },
  });
  async function logout() {
    const epoch = ++generation;
    update(null, null, [], 'checking');
    try {
      const result = await raw('/auth/logout', { method: 'POST' });
      if (epoch === generation) update(null, null, [], 'guest');
      return result;
    } catch (error) {
      if (epoch === generation) update(null, null, [], 'unavailable');
      throw error;
    }
  }
  return Object.freeze({
    snapshot,
    subscribe,
    bootstrap,
    refresh,
    login,
    revalidate,
    request,
    logout,
  });
}
