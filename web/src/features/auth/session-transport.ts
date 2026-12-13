import {
  isArray,
  isRecord,
  isString,
  isPositiveId,
  isNullableString,
  isIdempotencyKey,
} from '../../lib/wire-validation.ts';

export type RequestOptions = {
  method?: string;
  body?: unknown;
  auth?: boolean;
  retryAuth?: boolean;
  signal?: AbortSignal;
  headers?: { 'Idempotency-Key': string };
};
export type StaffRequestOptions = RequestOptions & {
  responseType?: 'json' | 'blob';
};
type RawOptions = StaffRequestOptions & { accessToken?: string | null };
export class ApiError extends Error {
  constructor(
    message: string,
    {
      status = 0,
      code = 'NETWORK_ERROR',
      requestId = null,
    }: { status?: number; code?: string; requestId?: string | null } = {}
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
  status: number;
  code: string;
  requestId: string | null;
}
export function isIdentity(value: unknown): value is {
  id: number;
  full_name: string;
  email?: string | null;
  role: string;
} {
  return (
    isRecord(value) &&
    isPositiveId(value.id) &&
    isString(value.full_name) &&
    !!value.full_name &&
    (value.email === undefined || isNullableString(value.email)) &&
    isString(value.role)
  );
}
function responseError(response: Response, payload: unknown, staff: boolean) {
  const data = isRecord(payload) ? payload : {};
  const errorDetails = isRecord(data.error) ? data.error : {};
  let message = isString(errorDetails.message)
    ? errorDetails.message
    : isString(data.detail)
      ? data.detail
      : `Request failed (${response.status}).`;
  if (staff && errorDetails.code === 'VALIDATION_ERROR' && isArray(errorDetails.details)) {
    const item = errorDetails.details.find(
      detail => isRecord(detail) && isString(detail.message) && isArray(detail.location)
    );
    if (isRecord(item) && isArray(item.location) && isString(item.message)) {
      const field = item.location.filter(x => isString(x) && x !== 'body').join('.');
      message += ` ${field ? field + ': ' : ''}${item.message}`;
    }
  }
  return new ApiError(message, {
    status: response.status,
    code: isString(errorDetails.code) && errorDetails.code ? errorDetails.code : 'HTTP_ERROR',
    requestId: staff
      ? null
      : isString(errorDetails.request_id) && errorDetails.request_id
        ? errorDetails.request_id
        : response.headers?.get?.('x-request-id') || null,
  });
}
export function createTransport(fetchImpl: typeof fetch, staff = false) {
  return async function raw(
    path: string,
    {
      method = 'GET',
      body,
      accessToken = null,
      signal,
      responseType = 'json',
      headers: extra,
    }: RawOptions = {}
  ): Promise<unknown> {
    const headers: Record<string, string> = { Accept: 'application/json' };
    if (extra !== undefined) {
      if (
        !isRecord(extra) ||
        Object.keys(extra).length !== 1 ||
        !isIdempotencyKey(extra['Idempotency-Key'])
      ) {
        throw new TypeError('Only a valid Idempotency-Key header is supported.');
      }
      headers['Idempotency-Key'] = extra['Idempotency-Key'];
    }
    const multipart = staff && typeof FormData !== 'undefined' && body instanceof FormData;
    if (body !== undefined && !multipart) headers['Content-Type'] = 'application/json';
    if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
    let response: Response;
    try {
      if (
        typeof path !== 'string' ||
        !/^\/[a-zA-Z0-9/_?&.=%-]*$/.test(path) ||
        path.startsWith('//') ||
        path.includes('..') ||
        /%2f|%5c/i.test(path)
      ) {
        throw new TypeError('Unsafe API path.');
      }
      response = await fetchImpl('/api/v1' + path, {
        method,
        credentials: 'include',
        cache: 'no-store',
        headers,
        ...(body === undefined
          ? {}
          : { body: multipart ? (body as FormData) : JSON.stringify(body) }),
        ...(signal ? { signal } : {}),
      });
    } catch {
      throw new ApiError(
        staff
          ? 'Unable to reach the API. Check your connection.'
          : 'Could not reach the API. Check your connection and retry.'
      );
    }
    if (staff && responseType === 'blob' && response.ok) return response.blob();
    let payload: unknown = null;
    if (response.status !== 204) {
      const text = await response.text();
      if (text) {
        try {
          payload = JSON.parse(text);
        } catch {
          /* invalid JSON is rejected by domain guards */
        }
      }
    }
    if (!response.ok) throw responseError(response, payload, staff);
    return payload;
  };
}

type SessionAccess = {
  token: () => string | null;
  epoch: () => number;
  refresh: () => Promise<unknown>;
  clear: () => void;
  onForbidden?: () => Promise<unknown>;
  staff?: boolean;
};
/** Only replay a rejected request within its original local identity generation. */
export function createAuthenticatedRequest(
  raw: ReturnType<typeof createTransport>,
  state: SessionAccess
) {
  const required = (retry = false) =>
    new ApiError(
      state.staff
        ? 'Manager sign-in required.'
        : retry
          ? 'Please sign in again.'
          : 'Sign in with a customer account to continue.',
      { status: 401, code: 'AUTH_REQUIRED' }
    );
  return async function request(
    path: string,
    { auth = true, retryAuth = true, ...options }: StaffRequestOptions = {}
  ): Promise<unknown> {
    if (!auth) return raw(path, options);
    const epoch = state.epoch();
    const assertCurrent = () => {
      if (state.epoch() !== epoch) {
        throw new ApiError(
          state.staff ? 'Staff session changed.' : 'Your session changed. Please retry.',
          { status: 401, code: 'SESSION_CHANGED' }
        );
      }
    };
    if (!state.token()) {
      const restored = await state.refresh();
      assertCurrent();
      if (!restored) throw required();
    }
    const sent = state.token();
    if (!sent) throw required();
    const send = async () => {
      assertCurrent();
      const result = await raw(path, {
        ...options,
        accessToken: state.token(),
      });
      assertCurrent();
      return result;
    };
    try {
      return await send();
    } catch (error) {
      assertCurrent();
      if (!(error instanceof ApiError) || error.code === 'SESSION_CHANGED') throw error;
      if (error.status === 403 && state.onForbidden) {
        await state.onForbidden();
        assertCurrent();
        throw error;
      }
      if (error.status !== 401 || !retryAuth) throw error;
      if (state.token() === sent) {
        const restored = await state.refresh();
        assertCurrent();
        if (!restored) throw required(true);
      }
      if (!state.token()) throw required(true);
      try {
        return await send();
      } catch (retryError) {
        if (
          retryError instanceof ApiError &&
          retryError.status === 401 &&
          retryError.code !== 'SESSION_CHANGED' &&
          state.epoch() === epoch
        ) {
          state.clear();
        }
        throw retryError;
      }
    }
  };
}
