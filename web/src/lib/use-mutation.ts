'use client';
import { useLayoutEffect, useRef, useState } from 'react';
import { createMutationGate } from './mutation-gate.ts';

/** Ordinary catalog writes only: no retries, optimistic writes or transaction reconciliation. */
export function useMutation(
  scope: string,
  {
    onError,
    onStart,
    onBusyChange,
  }: {
    onError: (error: unknown) => void;
    onStart: () => void;
    onBusyChange?: (busy: boolean) => void;
  }
) {
  const [busy, setBusy] = useState(false);
  const [gate] = useState(createMutationGate);
  const activeScope = useRef<string | null>(null);
  /* eslint-disable react-hooks/set-state-in-effect -- Reset pending UI when the mutation scope changes. */
  useLayoutEffect(() => {
    activeScope.current = scope;
    setBusy(false);
    return () => {
      activeScope.current = null;
      gate.invalidate();
    };
  }, [scope, gate]);
  /* eslint-enable react-hooks/set-state-in-effect */
  async function run<T>(
    request: () => Promise<T>,
    onSuccess: (result: T) => void,
    onSettled?: () => void
  ) {
    if (activeScope.current !== scope) return;
    await gate.run(request, {
      pending: value => {
        setBusy(value);
        onBusyChange?.(value);
        if (value) onStart();
      },
      success: onSuccess,
      error: onError,
      settled: onSettled,
    });
  }
  return { busy, run };
}
