'use client';
import { useState, type InputHTMLAttributes } from 'react';
import { FormField } from '@/components/forms';

type PasswordFieldProps = Omit<InputHTMLAttributes<HTMLInputElement>, 'type'> & {
  id: string;
  label: string;
  hint?: string;
  error?: string;
};
export function PasswordField({ id, label, hint, error, ...props }: PasswordFieldProps) {
  const [visible, setVisible] = useState(false);
  return (
    <div className="ss-password-field">
      <FormField
        {...props}
        id={id}
        label={label}
        hint={hint}
        error={error}
        type={visible ? 'text' : 'password'}
        className="ss-password-input"
      />
      <button
        type="button"
        className="ss-password-toggle"
        aria-controls={id}
        aria-pressed={visible}
        aria-label={`${visible ? 'Hide' : 'Show'} ${label.toLowerCase()}`}
        disabled={props.disabled}
        onClick={() => setVisible(value => !value)}
      >
        {visible ? 'Hide' : 'Show'}
      </button>
    </div>
  );
}
