'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  accessFailure,
  beginResource,
  finishResource,
  failResource,
  visibleResource,
  type ResourceRecord,
} from './resource-state.ts';

type Options<T> = {
  scope: string;
  enabled: boolean;
  load: () => Promise<T>;
  describeError: (error: unknown) => string;
  retain?: boolean;
};
/** One request updates the displayed records and confirms an explicit refresh. */
export function useResource<T>({ scope, enabled, load, describeError, retain = true }: Options<T>) {
  const [stored, setStored] = useState<ResourceRecord<T> | null>(null);
  const mounted = useRef(false);
  const sequence = useRef(0);
  const refresh = useCallback(async (): Promise<boolean> => {
    if (!mounted.current || !enabled) return false;
    const revision = ++sequence.current;
    setStored(previous => beginResource(previous, scope, revision, retain));
    try {
      const data = await load();
      if (!mounted.current || revision !== sequence.current) return false;
      setStored(previous =>
        previous?.scope === scope && previous.revision === revision
          ? finishResource(previous, data)
          : previous
      );
      return true;
    } catch (error) {
      if (!mounted.current || revision !== sequence.current) return false;
      setStored(previous =>
        previous?.scope === scope && previous.revision === revision
          ? failResource(previous, describeError(error), accessFailure(error))
          : previous
      );
      return false;
    }
  }, [scope, enabled, load, describeError, retain]);
  useEffect(() => {
    mounted.current = true;
    if (enabled) void refresh();
    else setStored(null);
    return () => {
      mounted.current = false;
      sequence.current += 1;
    };
  }, [enabled, refresh]);
  return {
    ...visibleResource(stored, scope, stored?.revision ?? 0, enabled, retain),
    refresh,
  };
}
