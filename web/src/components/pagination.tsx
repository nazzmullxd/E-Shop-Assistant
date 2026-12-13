import Link from 'next/link';
import { routeHref } from '@/lib/route-query.ts';
export function Pagination({
  path,
  query = '',
  page,
  hasPrevious,
  hasNext,
  totalItems,
}: {
  path: string;
  query?: string;
  page: number;
  hasPrevious: boolean;
  hasNext: boolean;
  totalItems?: number;
}) {
  const safePage = Number.isSafeInteger(page) && page > 0 ? page : 1;
  return (
    <nav className="storefront-pagination" aria-label="Pagination">
      {hasPrevious ? (
        <Link
          className="btn btn-outline-secondary"
          href={routeHref(path, query, { page: safePage - 1 })}
        >
          Previous
        </Link>
      ) : null}
      <span className="storefront-muted small">
        Page {safePage}
        {totalItems !== undefined ? ` · ${totalItems} total` : ''}
      </span>
      {hasNext ? (
        <Link
          className="btn btn-outline-secondary"
          href={routeHref(path, query, { page: safePage + 1 })}
        >
          Next
        </Link>
      ) : null}
    </nav>
  );
}
