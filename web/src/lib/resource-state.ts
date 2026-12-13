export type ResourceView<T> = { data: T | null; error: string; loading: boolean };
export type ResourceRecord<T> = ResourceView<T> & { scope: string; revision: number };
/** Read-only resource lifecycle; never use for transaction reconciliation. */
export function resourceScope(...parts: unknown[]): string {
  return JSON.stringify(parts);
}
export function beginResource<T>(
  previous: ResourceRecord<T> | null,
  scope: string,
  revision: number,
  retain: boolean
): ResourceRecord<T> {
  return {
    scope,
    revision,
    data: retain && previous?.scope === scope ? previous.data : null,
    error: '',
    loading: true,
  };
}
export function finishResource<T>(previous: ResourceRecord<T>, data: T): ResourceRecord<T> {
  return { ...previous, data, error: '', loading: false };
}
export function failResource<T>(
  previous: ResourceRecord<T>,
  error: string,
  discard: boolean
): ResourceRecord<T> {
  return { ...previous, data: discard ? null : previous.data, error, loading: false };
}
export function visibleResource<T>(
  stored: ResourceRecord<T> | null,
  scope: string,
  revision: number,
  enabled: boolean,
  retain: boolean
): ResourceView<T> {
  if (!enabled) return { data: null, error: '', loading: false };
  if (stored?.scope !== scope) return { data: null, error: '', loading: true };
  if (stored.revision !== revision) {
    return { data: retain ? stored.data : null, error: '', loading: true };
  }
  return { data: stored.data, error: stored.error, loading: stored.loading };
}
export function accessFailure(error: unknown): boolean {
  const status = (error as { status?: unknown } | null)?.status;
  return typeof status === 'number' && [401, 403, 404].includes(status);
}
