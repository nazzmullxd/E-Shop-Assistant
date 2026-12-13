'use client';
import { useEffect, useState } from 'react';
import { useManagerAuth } from '@/features/auth/manager-auth-provider';
import {
  catalogErrorMessage,
  createCatalogAdminClient,
  type AdminCategory,
} from './catalog-admin-client.ts';

/** API-backed, searchable category choice. Never submits labels in place of IDs. */
export function CategoryPicker({
  id,
  label,
  value,
  onChange,
  emptyLabel = 'All categories',
  excludeId,
  disabled = false,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (id: string) => void;
  emptyLabel?: string;
  excludeId?: number | null;
  disabled?: boolean;
}) {
  const { session, permissions, status } = useManagerAuth();
  const [search, setSearch] = useState('');
  const [options, setOptions] = useState<AdminCategory[]>([]);
  const [selected, setSelected] = useState<AdminCategory | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [hasMore, setHasMore] = useState(false);
  const rights = permissions.join('|');
  useEffect(() => {
    if (status !== 'authenticated') return;
    let active = true;
    const t = setTimeout(
      () => {
        setLoading(true);
        setError('');
        void createCatalogAdminClient(session, () => permissions)
          .categories({ q: search, page: 1, page_size: 100, sort_by: 'name' })
          .then(reply => {
            if (active) {
              setOptions(reply.data);
              setHasMore(reply.pagination.has_next);
            }
          })
          .catch(err => {
            if (active) {
              setOptions([]);
              setError(catalogErrorMessage(err));
            }
          })
          .finally(() => {
            if (active) setLoading(false);
          });
      },
      search ? 220 : 0
    );
    return () => {
      active = false;
      clearTimeout(t);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status, session, rights, search]);
  useEffect(() => {
    if (!value || status !== 'authenticated') {
      return;
    }
    if (options.some(x => String(x.id) === value) || selected?.id === Number(value)) return;
    let active = true;
    void createCatalogAdminClient(session, () => permissions)
      .category(value)
      .then(reply => {
        if (active) setSelected(reply);
      })
      .catch(() => {
        if (active) setSelected(null);
      });
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value, options, session, status, rights]);
  const visible = options.filter(option => option.id !== excludeId);
  const chosen =
    visible.find(option => String(option.id) === value) ||
    (selected?.id === Number(value) && selected.id !== excludeId ? selected : null);
  return (
    <div className="ss-category-picker">
      <label className="form-label" htmlFor={id}>
        {label}
      </label>
      <input
        type="search"
        id={`${id}-search`}
        className="form-control ss-picker-search"
        value={search}
        maxLength={100}
        onChange={event => setSearch(event.target.value)}
        placeholder="Find a category by name"
        aria-label={`Search ${label.toLowerCase()}`}
      />
      <select
        className="form-select"
        id={id}
        value={value}
        disabled={disabled || (loading && options.length === 0)}
        onChange={event => onChange(event.target.value)}
      >
        <option value="">{emptyLabel}</option>
        {chosen && !visible.some(option => option.id === chosen.id) ? (
          <option value={chosen.id}>{chosen.name}</option>
        ) : null}
        {!chosen && value ? (
          <option value={value}>Category #{value} (name unavailable)</option>
        ) : null}
        {visible.map(option => (
          <option key={option.id} value={option.id}>
            {option.name}
            {option.slug ? ` · ${option.slug}` : ''}
          </option>
        ))}
      </select>
      <p className="ss-picker-help" role="status">
        {error
          ? `Category lookup failed: ${error}`
          : loading
            ? 'Loading category choices…'
            : hasMore
              ? 'Showing the first 100 matches; refine your search to find other categories.'
              : 'Choose from real catalog categories.'}
      </p>
    </div>
  );
}
