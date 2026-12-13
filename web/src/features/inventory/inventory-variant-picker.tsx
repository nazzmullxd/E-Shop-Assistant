'use client';
import { TableButton } from '@/components/table-button';

import { useEffect, useRef, useState, type FormEvent } from 'react';
import { useManagerAuth } from '@/features/auth/manager-auth-provider';
import { canManage } from '@/features/workspace/workspace-access.ts';
import {
  CATALOG_PERMISSIONS,
  createCatalogAdminClient,
  catalogErrorMessage,
  type AdminProduct,
} from '@/features/catalog/catalog-admin-client.ts';
import { ManagerIcon } from '@/features/workspace/manager-icons';

/** Optional human-readable catalog lookup. Inventory-only staff retain the exact ID workflow. */
export function InventoryVariantPicker({
  onSelect,
  disabled = false,
}: {
  onSelect: (variantId: number) => void;
  disabled?: boolean;
}) {
  const { user, permissions, session } = useManagerAuth();
  const canSearch = canManage(user, permissions, CATALOG_PERMISSIONS.read);
  const request = useRef(0);
  const [query, setQuery] = useState('');
  const [items, setItems] = useState<AdminProduct[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  /* eslint-disable react-hooks/set-state-in-effect -- Clear search results when the authenticated actor changes. */
  useEffect(() => {
    request.current += 1;
    setItems(null);
    setError('');
    setLoading(false);
  }, [user?.id]);
  /* eslint-enable react-hooks/set-state-in-effect */
  const search = async (event: FormEvent) => {
    event.preventDefault();
    if (!canSearch || disabled || loading) return;
    const current = ++request.current;
    setLoading(true);
    setError('');
    setItems(null);
    try {
      const result = await createCatalogAdminClient(
        session,
        () => session.snapshot().permissions
      ).products({ q: query.trim(), page: 1, page_size: 20 });
      if (current === request.current) {
        setItems(result.data);
      }
    } catch (cause) {
      if (current === request.current) setError(catalogErrorMessage(cause));
    } finally {
      if (current === request.current) setLoading(false);
    }
  };
  if (!canSearch) {
    return (
      <p className="ss-inv-selector-note">
        Catalog lookup is unavailable for this role. Enter the variant ID supplied by your stock
        records.
      </p>
    );
  }
  return (
    <div className="ss-inv-variant-search">
      <form
        className="ss-inv-search-form"
        onSubmit={e => void search(e)}
        role="search"
        aria-label="Find product variants"
      >
        <label htmlFor="ss-inv-product-search">Find a product and variant</label>
        <div className="ss-inv-search-row">
          <input
            id="ss-inv-product-search"
            className="form-control"
            type="search"
            value={query}
            maxLength={100}
            disabled={loading || disabled}
            placeholder="Search product name or keyword"
            onChange={e => setQuery(e.target.value)}
          />
          <TableButton variant="secondary" disabled={loading || disabled} type="submit">
            <ManagerIcon name="search" size={16} />
            {loading ? 'Searching…' : 'Search catalog'}
          </TableButton>
        </div>
      </form>
      {error ? (
        <p role="alert" className="ss-inv-selector-error">
          {error}
        </p>
      ) : null}
      {items?.length === 0 ? (
        <p className="ss-inv-selector-note">
          No products match. Search another name or enter a known variant ID.
        </p>
      ) : null}
      {items && items.length > 0 ? (
        <div className="ss-inv-search-results" aria-label="Matching product variants">
          {items.map(item => (
            <div className="ss-inv-search-product" key={item.id}>
              <div>
                <strong>{item.name}</strong>
                <small>{item.brand ?? item.slug}</small>
              </div>
              <div className="ss-inv-product-variants">
                {item.variants.length ? (
                  item.variants.map(variant => (
                    <button
                      key={variant.id}
                      type="button"
                      disabled={disabled}
                      className="ss-inv-variant-result"
                      onClick={() => {
                        onSelect(variant.id);
                        setItems(null);
                      }}
                    >
                      <span>{variant.variant_name || variant.sku || `Variant #${variant.id}`}</span>
                      <small>
                        {variant.sku ? `SKU ${variant.sku} · ` : ''}#{variant.id} ·{' '}
                        {variant.unit_code}
                      </small>
                    </button>
                  ))
                ) : (
                  <small>No variants returned for this product.</small>
                )}
              </div>
            </div>
          ))}
          <p className="ss-inv-selector-note">
            Showing up to 20 products. Refine your search for additional matches.
          </p>
        </div>
      ) : null}
    </div>
  );
}
