import type {
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
  TextareaHTMLAttributes,
} from 'react';

type FieldMeta = { label: string; hint?: string; error?: string; id: string };
type AriaField = Pick<InputHTMLAttributes<HTMLInputElement>, 'aria-describedby' | 'aria-invalid'>;
function fieldAria(id: string, props: AriaField, hint?: string, error?: string): AriaField {
  return {
    'aria-invalid': !!error || props['aria-invalid'] || undefined,
    'aria-describedby':
      [props['aria-describedby'], hint ? `${id}-hint` : null, error ? `${id}-error` : null]
        .filter(Boolean)
        .join(' ') || undefined,
  };
}
function FieldFrame({ id, label, hint, error, children }: FieldMeta & { children: ReactNode }) {
  return (
    <div className="ss-field">
      <label className="form-label" htmlFor={id}>
        {label}
      </label>
      {children}
      {hint ? (
        <p className="ss-field-hint" id={`${id}-hint`}>
          {hint}
        </p>
      ) : null}
      {error ? (
        <p className="ss-field-error" id={`${id}-error`}>
          {error}
        </p>
      ) : null}
    </div>
  );
}
export function FormField({
  label,
  hint,
  error,
  id,
  className = '',
  ...props
}: InputHTMLAttributes<HTMLInputElement> & FieldMeta) {
  return (
    <FieldFrame {...{ id, label, hint, error }}>
      <input
        id={id}
        className={`form-control ss-field-input ${className}`.trim()}
        {...props}
        {...fieldAria(id, props, hint, error)}
      />
    </FieldFrame>
  );
}
export function SelectField({
  id,
  label,
  children,
  hint,
  error,
  className = '',
  ...props
}: SelectHTMLAttributes<HTMLSelectElement> & FieldMeta & { children: ReactNode }) {
  return (
    <FieldFrame {...{ id, label, hint, error }}>
      <select
        id={id}
        className={`form-select ss-field-input ${className}`.trim()}
        {...props}
        {...fieldAria(id, props, hint, error)}
      >
        {children}
      </select>
    </FieldFrame>
  );
}
export function TextareaField({
  id,
  label,
  hint,
  error,
  className = '',
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement> & FieldMeta) {
  return (
    <FieldFrame {...{ id, label, hint, error }}>
      <textarea
        id={id}
        className={`form-control ss-field-input ${className}`.trim()}
        {...props}
        {...fieldAria(id, props, hint, error)}
      />
    </FieldFrame>
  );
}
