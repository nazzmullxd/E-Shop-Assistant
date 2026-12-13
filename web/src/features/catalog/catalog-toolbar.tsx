'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import type { CatalogCategory } from './catalog-client.ts';

const sortOptions = [
  { value: 'featured', label: 'Featured' },
  { value: 'name_asc', label: 'Name: A–Z' },
  { value: 'name_desc', label: 'Name: Z–A' },
  { value: 'price_asc', label: 'Price: low to high' },
  { value: 'price_desc', label: 'Price: high to low' },
  { value: 'newest', label: 'Newest' },
] as const;

export function CatalogToolbar({
  q,
  category,
  sortBy,
  categories,
}: {
  q: string;
  category: string;
  sortBy: string;
  categories: CatalogCategory[];
}) {
  const [filtersOpen, setFiltersOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const activeCount = Number(Boolean(category)) + Number(sortBy !== 'featured');

  useEffect(() => {
    if (!filtersOpen) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const panel = panelRef.current;
    const trigger = triggerRef.current;
    panel?.querySelector<HTMLElement>('select')?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        setFiltersOpen(false);
        return;
      }
      if (event.key !== 'Tab' || !panel) return;
      const focusable = Array.from(
        panel.querySelectorAll<HTMLElement>(
          'a[href],button:not([disabled]),select:not([disabled]),input:not([disabled]),[tabindex]:not([tabindex="-1"])'
        )
      ).filter(element => element.offsetParent !== null);
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      document.body.style.overflow = previousOverflow;
      trigger?.focus();
    };
  }, [filtersOpen]);

  return (
    <section className="ss-catalog-toolbar" aria-label="Search and filter products">
      <form action="/products" method="GET" className="ss-catalog-form">
        <div className="ss-catalog-search-row">
          <label className="ss-catalog-search-field" htmlFor="catalog-query">
            <span>Search products</span>
            <input
              id="catalog-query"
              name="q"
              type="search"
              maxLength={100}
              defaultValue={q}
              placeholder="Search by product name or brand"
              autoComplete="off"
            />
          </label>
          <button className="ss-catalog-search-submit" type="submit">
            Search
          </button>
          <button
            ref={triggerRef}
            className="ss-catalog-filter-toggle"
            type="button"
            aria-expanded={filtersOpen}
            aria-controls="ss-catalog-filter-panel"
            onClick={() => setFiltersOpen(true)}
          >
            <span aria-hidden="true">☷</span> Filters
            {activeCount ? <span className="ss-catalog-filter-count">{activeCount}</span> : null}
          </button>
        </div>
        <div className={`ss-catalog-filter-panel ${filtersOpen ? 'is-open' : ''}`}>
          {filtersOpen ? (
            <button
              type="button"
              className="ss-catalog-filter-scrim"
              aria-label="Close filters"
              aria-hidden="true"
              tabIndex={-1}
              onClick={() => setFiltersOpen(false)}
            />
          ) : null}
          <div
            ref={panelRef}
            id="ss-catalog-filter-panel"
            className="ss-catalog-filter-dialog"
            role={filtersOpen ? 'dialog' : 'group'}
            aria-modal={filtersOpen || undefined}
            aria-labelledby="ss-catalog-filter-title"
          >
            <div className="ss-catalog-filter-heading">
              <div>
                <span className="ss-catalog-filter-eyebrow">Refine results</span>
                <h2 id="ss-catalog-filter-title">Filters and sorting</h2>
              </div>
              <button
                type="button"
                className="ss-catalog-filter-close"
                onClick={() => setFiltersOpen(false)}
                aria-label="Close filters"
              >
                ×
              </button>
            </div>
            <label className="ss-catalog-select-field" htmlFor="catalog-category">
              <span>Category</span>
              <select id="catalog-category" name="category" defaultValue={category}>
                <option value="">All categories</option>
                {category && !categories.some(item => item.slug === category) ? (
                  <option value={category}>{category} (not listed)</option>
                ) : null}
                {categories.map(item => (
                  <option value={item.slug} key={item.id}>
                    {item.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="ss-catalog-select-field" htmlFor="catalog-sort">
              <span>Sort products</span>
              <select id="catalog-sort" name="sort_by" defaultValue={sortBy}>
                {sortOptions.map(option => (
                  <option value={option.value} key={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
            <div className="ss-catalog-filter-actions">
              <button className="ss-catalog-apply" type="submit">
                Apply filters
              </button>
              <Link className="ss-catalog-clear" href="/products">
                Clear all
              </Link>
            </div>
          </div>
        </div>
      </form>
    </section>
  );
}
