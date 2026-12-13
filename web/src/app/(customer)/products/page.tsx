import Link from 'next/link';
import { catalog } from '@/features/catalog/catalog-server';
import { ProductTile } from '@/features/catalog/product-tile';
import { CatalogToolbar } from '@/features/catalog/catalog-toolbar';
import { EmptyState, Notice } from '@/components/states';
import { Pagination } from '@/components/pagination';
import { normalizedQuery, routeHref } from '@/lib/route-query.ts';

type Params = Promise<Record<string, string | string[] | undefined>>;
const sortLabels: Record<string, string> = {
  featured: 'Featured',
  name_asc: 'Name: A–Z',
  name_desc: 'Name: Z–A',
  price_asc: 'Price: low to high',
  price_desc: 'Price: high to low',
  newest: 'Newest',
};
export const dynamic = 'force-dynamic';

export default async function Products({ searchParams }: { searchParams: Params }) {
  const raw = await searchParams;
  const incoming = new URLSearchParams();
  for (const [key, value] of Object.entries(raw)) {
    if (typeof value === 'string') incoming.set(key, value);
  }
  const query = normalizedQuery(incoming, ['q', 'category', 'sort_by', 'page']);
  const page = Math.min(100000, Number(query.get('page') || 1));
  const q = query.get('q') || '';
  const category = query.get('category') || '';
  const sortBy = query.get('sort_by') || 'featured';
  const [categoriesResult, productsResult] = await Promise.allSettled([
    catalog.categories(),
    catalog.products({ page, pageSize: 24, q, category, sortBy }),
  ]);
  const categories = categoriesResult.status === 'fulfilled' ? categoriesResult.value : [];
  const result = productsResult.status === 'fulfilled' ? productsResult.value : null;
  const missingCategory =
    productsResult.status === 'rejected' &&
    typeof productsResult.reason === 'object' &&
    productsResult.reason?.status === 404 &&
    Boolean(category);
  const categoryLabel = categories.find(item => item.slug === category)?.name || category;
  const activeFilters = [
    ...(q
      ? [
          {
            label: `Search: ${q}`,
            href: routeHref('/products', query.toString(), { q: null, page: null }),
          },
        ]
      : []),
    ...(category
      ? [
          {
            label: `Category: ${categoryLabel}`,
            href: routeHref('/products', query.toString(), { category: null, page: null }),
          },
        ]
      : []),
    ...(sortBy !== 'featured'
      ? [
          {
            label: `Sort: ${sortLabels[sortBy] || sortBy}`,
            href: routeHref('/products', query.toString(), { sort_by: null, page: null }),
          },
        ]
      : []),
  ];
  return (
    <div className="container-xl storefront-page-shell ss-catalog-page">
      <header className="ss-catalog-page-heading">
        <div>
          <span className="storefront-kicker">Shop the catalog</span>
          <h1>Find what you need</h1>
          <p>Browse the products available in the SmartStock catalog.</p>
        </div>
        <Link className="ss-catalog-cart-link" href="/cart">
          <span aria-hidden="true">▣</span> View cart
        </Link>
      </header>

      <CatalogToolbar q={q} category={category} sortBy={sortBy} categories={categories} />

      {activeFilters.length ? (
        <div className="ss-catalog-active-filters" aria-label="Active filters">
          <span className="ss-catalog-active-label">Active:</span>
          {activeFilters.map(filter => (
            <Link href={filter.href} className="ss-catalog-filter-chip" key={filter.label}>
              {filter.label}
              <span aria-hidden="true">×</span>
              <span className="ss-visually-hidden">Remove filter</span>
            </Link>
          ))}
          <Link href="/products" className="ss-catalog-clear-all">
            Clear all
          </Link>
        </div>
      ) : null}

      {categoriesResult.status === 'rejected' ? (
        <Notice tone="warning">
          Categories could not be loaded. You can still search and browse products.
        </Notice>
      ) : null}
      {missingCategory ? (
        <Notice tone="warning">
          This category is not currently available.{' '}
          <Link href="/products">Clear category filter</Link>
        </Notice>
      ) : productsResult.status === 'rejected' ? (
        <Notice tone="danger">Product results could not be loaded. Please retry.</Notice>
      ) : result ? (
        <>
          <div className="ss-catalog-results-bar">
            <div>
              <strong>{result.pagination.total_items.toLocaleString('en-BD')}</strong>{' '}
              {result.pagination.total_items === 1 ? 'product' : 'products'} found
              {q ? (
                <span>
                  {' '}
                  for <strong>“{q}”</strong>
                </span>
              ) : null}
            </div>
            <span>
              {sortLabels[sortBy] || 'Featured'} · Page {result.pagination.page}
              {result.pagination.total_pages > 0 ? ` of ${result.pagination.total_pages}` : ''}
            </span>
          </div>
          {result.data.length ? (
            <div className="ss-catalog-product-grid">
              {result.data.map(product => (
                <ProductTile key={product.id} product={product} />
              ))}
            </div>
          ) : (
            <EmptyState
              title="No products match these filters"
              message="Try a different search term or remove one of the active filters."
              actionLabel="Clear all filters"
              actionHref="/products"
            />
          )}
          {result.pagination.has_next || result.pagination.has_previous ? (
            <Pagination
              path="/products"
              query={query.toString()}
              page={result.pagination.page}
              hasNext={result.pagination.has_next}
              hasPrevious={result.pagination.has_previous}
              totalItems={result.pagination.total_items}
            />
          ) : null}
        </>
      ) : null}
    </div>
  );
}
