'use client';

import { useState } from 'react';
import { ApiError } from '@/features/auth/session-transport.ts';
import { useMutation } from '@/lib/use-mutation';
import type { Pagination } from '@/lib/wire-validation.ts';

export const accountError = (error: unknown) =>
  error instanceof Error ? error.message : 'The request could not be completed.';
export const accountDate = (value: string | null) =>
  value ? new Date(value).toLocaleString() : 'Not recorded';

/** Never automatically replay account writes after an unconfirmed response. */
export function useAccountAction(scope: string) {
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [uncertain, setUncertain] = useState(false);
  const mutation = useMutation(scope, {
    onStart: () => {
      setError('');
      setNotice('');
    },
    onError: error => {
      setError(accountError(error));
      if (
        error instanceof TypeError ||
        (error instanceof ApiError && (error.status === 0 || error.status >= 500))
      ) {
        setUncertain(true);
        setNotice(
          'The outcome could not be confirmed. Refresh and review the current records before another change.'
        );
      }
    },
  });
  return {
    busy: mutation.busy,
    error,
    notice,
    uncertain,
    reconciled: () => {
      setUncertain(false);
      setError('');
      setNotice('Current records refreshed. Review them before submitting another change.');
    },
    async run<T>(operation: () => Promise<T>, success: (result: T) => void) {
      if (uncertain) return;
      await mutation.run(operation, success);
    },
    setNotice,
  };
}
export function AccountMessages({ error, notice }: { error?: string; notice?: string }) {
  return (
    <>
      {error && (
        <p className="alert alert-danger" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <p className="alert alert-info" role="status">
          {notice}
        </p>
      )}
    </>
  );
}
export function AccountPager({
  pagination,
  busy,
  onPage,
}: {
  pagination: Pagination;
  busy: boolean;
  onPage: (page: number) => void;
}) {
  return (
    <nav className="ss-support-pagination" aria-label="Results pages">
      <button
        className="btn btn-outline-secondary"
        type="button"
        disabled={busy || !pagination.has_previous}
        onClick={() => onPage(pagination.page - 1)}
      >
        Previous
      </button>
      <span>
        Page {pagination.page} of {Math.max(1, pagination.total_pages)} · {pagination.total_items}{' '}
        records
      </span>
      <button
        className="btn btn-outline-secondary"
        type="button"
        disabled={busy || !pagination.has_next}
        onClick={() => onPage(pagination.page + 1)}
      >
        Next
      </button>
    </nav>
  );
}
