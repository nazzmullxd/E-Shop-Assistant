/** Local single-flight runner. Invalidation suppresses UI completion, not the server write. */
export function createMutationGate() {
  let current: symbol | null = null;
  return {
    invalidate() {
      current = null;
    },
    async run<T>(
      request: () => Promise<T>,
      callbacks: {
        pending: (busy: boolean) => void;
        success: (value: T) => void;
        error: (error: unknown) => void;
        settled?: () => void;
      }
    ) {
      if (current !== null) return;
      const ticket = (current = Symbol('mutation'));
      callbacks.pending(true);
      try {
        const result = await request();
        if (current === ticket) callbacks.success(result);
      } catch (error) {
        if (current === ticket) callbacks.error(error);
      } finally {
        if (current === ticket) {
          current = null;
          callbacks.pending(false);
          callbacks.settled?.();
        }
      }
    },
  };
}
