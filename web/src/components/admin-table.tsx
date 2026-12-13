import { TableButton } from './table-button';
import type { FormEvent, ReactNode } from 'react';

/** Shared administrative table controls. The API owns filtering and ordering. */
export type TableVariant = 'simple' | 'operational' | 'detail' | 'compact';
export type DataColumn<T> = {
  key: string;
  title: string;
  render: (row: T) => ReactNode;
  align?: 'start' | 'center' | 'end';
  mobileLabel?: string;
  mobileHidden?: boolean;
};
export function DataTable<T>({
  caption,
  rows,
  columns,
  rowKey,
  variant = 'simple',
  emptyLabel = 'No records found.',
}: {
  caption: string;
  rows: readonly T[];
  columns: readonly DataColumn<T>[];
  rowKey: (row: T) => string | number;
  variant?: TableVariant;
  emptyLabel?: string;
}) {
  return (
    <div className={`ss-table-scroll ss-table--${variant}`}>
      <table className="ss-data-table">
        <caption className="visually-hidden">{caption}</caption>
        <thead>
          <tr>
            {columns.map(column => (
              <th
                key={column.key}
                scope="col"
                className={column.align ? `ss-cell-${column.align}` : undefined}
              >
                {column.title}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.length ? (
            rows.map(row => (
              <tr key={rowKey(row)}>
                {columns.map(column => (
                  <td
                    key={column.key}
                    data-label={column.mobileLabel ?? column.title}
                    data-mobile-hidden={column.mobileHidden ? 'true' : undefined}
                    className={column.align ? `ss-cell-${column.align}` : undefined}
                  >
                    {column.render(row)}
                  </td>
                ))}
              </tr>
            ))
          ) : (
            <tr className="ss-table-empty-row">
              <td colSpan={columns.length}>{emptyLabel}</td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
export function TableFilterBar({
  children,
  onSubmit,
  actions,
}: {
  children: ReactNode;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  actions?: ReactNode;
}) {
  return (
    <form className="ss-table-filterbar" role="search" onSubmit={onSubmit}>
      <div className="ss-table-filter-fields">{children}</div>
      <div className="ss-table-filter-actions">{actions}</div>
    </form>
  );
}
export function TablePager({
  page,
  totalPages,
  totalItems,
  hasPrevious,
  hasNext,
  onPageChange,
  disabled = false,
  label = 'Data',
}: {
  page: number;
  totalPages: number;
  totalItems: number;
  hasPrevious: boolean;
  hasNext: boolean;
  onPageChange: (page: number) => void;
  disabled?: boolean;
  label?: string;
}) {
  const total = Math.max(1, totalPages);
  return (
    <nav className="ss-table-pager" aria-label={`${label} pagination`}>
      <p className="ss-table-pager-summary">
        <strong>{totalItems.toLocaleString()}</strong> total · Page {page} of {total}
      </p>
      <div className="ss-table-pager-actions">
        <TableButton
          type="button"
          variant="secondary"
          disabled={disabled || !hasPrevious}
          onClick={() => onPageChange(page - 1)}
          aria-label={`Previous ${label.toLowerCase()} page`}
        >
          Previous
        </TableButton>
        <span aria-live="polite">
          {page} / {total}
        </span>
        <TableButton
          type="button"
          variant="secondary"
          disabled={disabled || !hasNext}
          onClick={() => onPageChange(page + 1)}
          aria-label={`Next ${label.toLowerCase()} page`}
        >
          Next
        </TableButton>
      </div>
    </nav>
  );
}
export function StatusBadge({
  label,
  tone = 'neutral',
}: {
  label: string;
  tone?: 'neutral' | 'success' | 'warning' | 'danger' | 'info';
}) {
  return (
    <span className={`ss-table-status ss-table-status-${tone}`}>
      <span className="ss-table-status-dot" aria-hidden="true" />
      {label}
    </span>
  );
}
export function TableMessage({
  title,
  message,
  children,
  kind = 'empty',
}: {
  title: string;
  message: string;
  children?: ReactNode;
  kind?: 'empty' | 'error' | 'loading' | 'restricted';
}) {
  return (
    <div
      className={`ss-table-message ss-table-message-${kind}`}
      role={kind === 'loading' ? 'status' : kind === 'error' ? 'alert' : undefined}
    >
      <strong>{title}</strong>
      <p>{message}</p>
      {children ? <div className="ss-table-message-actions">{children}</div> : null}
    </div>
  );
}
