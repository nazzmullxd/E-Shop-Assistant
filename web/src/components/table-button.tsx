import type { ButtonHTMLAttributes } from 'react';
type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger';
};
/** Existing table styling, native button semantics, safe non-submit default. */
export function TableButton({
  variant = 'secondary',
  className = '',
  type = 'button',
  ...props
}: Props) {
  return (
    <button
      type={type}
      className={`ss-table-button ss-table-button-${variant} ${className}`.trim()}
      {...props}
    />
  );
}
