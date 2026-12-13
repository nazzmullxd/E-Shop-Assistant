import {
  ApiError,
  createTransport,
  createAuthenticatedRequest,
  isIdentity,
  type RequestOptions,
} from './session-transport.ts';
import { isRecord, isString, readData, isNullableString } from '../../lib/wire-validation.ts';
export { ApiError };
export type { RequestOptions };
export type CustomerIdentity = {
  id: number;
  full_name: string;
  email: string | null;
  role: 'customer';
};
export type CustomerAuthStatus =
  | 'checking'
  | 'authenticated'
  | 'guest'
  | 'unavailable'
  | 'wrong_role';
export type CustomerSnapshot = {
  user: CustomerIdentity | null;
  status: CustomerAuthStatus;
};
export interface CustomerSession {
  snapshot(): CustomerSnapshot;
  subscribe(fn: () => void): () => void;
  bootstrap(): Promise<CustomerIdentity | null>;
  refresh(): Promise<CustomerIdentity | null>;
  request(path: string, options?: RequestOptions): Promise<unknown>;
  login(email: string, password: string): Promise<CustomerIdentity>;
  logout(): Promise<unknown>;
}

// Customer-only session controller. Never persists bearer tokens to browser storage.
// All authenticated responses are private, no-store and validated by FastAPI.
function isCustomer(value: unknown): value is CustomerIdentity {
  return isIdentity(value) && value.role === 'customer' && isNullableString(value.email);
}
function assertCustomer(data: unknown) {
  if (
    !isRecord(data) ||
    !isCustomer(data.user) ||
    !isString(data.access_token) ||
    !data.access_token
  ) {
    throw new ApiError('Only customer accounts can use this storefront.', {
      status: 403,
      code: 'CUSTOMER_ONLY',
    });
  }
  return { user: data.user, accessToken: data.access_token };
}

export function createCustomerSession(
  fetchImpl: typeof fetch = (...args) => fetch(...args)
): CustomerSession {
  let token: string | null = null;
  let user: CustomerIdentity | null = null;
  let status: CustomerAuthStatus = 'checking';
  let refreshFlight: Promise<CustomerIdentity | null> | null = null;
  let bootstrapFlight: Promise<CustomerIdentity | null> | null = null;
  let generation = 0;
  const subscribers = new Set<() => void>();
  const snapshot = () => ({ user, status }); // The access token is intentionally never exposed through context.
  const emit = () => {
    for (const subscriber of subscribers) subscriber();
  };
  const update = (
    nextToken: string | null,
    nextUser: CustomerIdentity | null,
    nextStatus: CustomerAuthStatus
  ) => {
    token = nextToken;
    user = nextUser;
    status = nextStatus;
    emit();
  };
  const subscribe = (subscriber: () => void) => {
    subscribers.add(subscriber);
    return () => subscribers.delete(subscriber);
  };

  const rawRequest = createTransport(fetchImpl);
  async function validateIdentity(data: unknown) {
    const { user: declared, accessToken } = assertCustomer(data);
    const verified = readData(await rawRequest('/auth/me', { accessToken }));
    if (!isCustomer(verified) || verified.id !== declared.id) {
      throw new ApiError('Customer session identity could not be confirmed.', {
        status: 403,
        code: 'CUSTOMER_ONLY',
      });
    }
    return { verified, accessToken };
  }

  async function refresh() {
    if (refreshFlight) return refreshFlight;
    const currentGeneration = generation;
    refreshFlight = (async () => {
      try {
        const result = await rawRequest('/auth/refresh', { method: 'POST' });
        const { verified, accessToken } = await validateIdentity(readData(result));
        if (generation !== currentGeneration) return null; // Logout/login occurred mid-refresh.
        if (user && user.id !== verified.id) generation++;
        update(accessToken, verified, 'authenticated');
        return verified;
      } catch (error) {
        if (generation !== currentGeneration) return null;
        if (user) generation++; // Invalidate outstanding requests when the identity is lost.
        if (error instanceof ApiError && (error.status === 401 || error.code === 'CUSTOMER_ONLY')) {
          update(null, null, error.code === 'CUSTOMER_ONLY' ? 'wrong_role' : 'guest');
          return null;
        }
        // A network error/503 must not be confused with a logged-out account.
        update(null, null, 'unavailable');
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
    status = 'checking';
    emit();
    bootstrapFlight = refresh().finally(() => {
      bootstrapFlight = null;
    });
    return bootstrapFlight;
  }

  const request = createAuthenticatedRequest(rawRequest, {
    token: () => token,
    epoch: () => generation,
    refresh,
    clear: () => {
      generation++;
      update(null, null, 'guest');
    },
  });

  async function login(email: string, password: string) {
    const loginGeneration = ++generation;
    update(null, null, 'checking');
    try {
      const result = await rawRequest('/auth/customer/login', {
        method: 'POST',
        body: { email, password },
      });
      const { verified, accessToken } = await validateIdentity(readData(result));
      if (generation !== loginGeneration) {
        throw new ApiError('Login was cancelled.', {
          status: 401,
          code: 'SESSION_CHANGED',
        });
      }
      update(accessToken, verified, 'authenticated');
      return verified;
    } catch (error) {
      if (generation === loginGeneration) update(null, null, 'guest');
      throw error;
    }
  }

  async function logout() {
    generation++;
    update(null, null, 'guest');
    // Cookie deletion/revocation belongs to FastAPI. Errors MUST reach the UI:
    // local cleanup alone cannot guarantee that a server session was revoked.
    return rawRequest('/auth/logout', { method: 'POST' });
  }

  return Object.freeze({
    snapshot,
    subscribe,
    bootstrap,
    refresh,
    request,
    login,
    logout,
  });
}
