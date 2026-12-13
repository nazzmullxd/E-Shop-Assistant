'use client';
import { useState, type FormEvent } from 'react';
/** Draft filters are distinct from the last submitted server query. */
export function useTableFilters<T extends object>(defaults: T) {
  const [draft, setDraft] = useState<T>(() => ({ ...defaults }));
  const [filters, setFilters] = useState<T>(() => ({ ...defaults }));
  const [page, setPage] = useState(1);
  const apply = (event: FormEvent) => {
    event.preventDefault();
    setPage(1);
    setFilters({ ...draft });
  };
  const reset = () => {
    setDraft({ ...defaults });
    setFilters({ ...defaults });
    setPage(1);
  };
  return { draft, setDraft, filters, page, setPage, apply, reset };
}
