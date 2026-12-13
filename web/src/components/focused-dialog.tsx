'use client';
import { TableButton } from './table-button';

import { useEffect, useId, useRef, type ReactNode, type RefObject } from 'react';

/** Shared modal lifecycle, also used by the cart's compact alert dialog. */
export function useDialogFocus(
  dialogRef: RefObject<HTMLElement | null>,
  onClose: () => void,
  busy = false,
  open = true,
  initialFocus?: RefObject<HTMLElement | null>,
  returnFocus?: RefObject<HTMLElement | null>
) {
  const onCloseRef = useRef(onClose);
  const busyRef = useRef(busy);
  useEffect(() => {
    onCloseRef.current = onClose;
    busyRef.current = busy;
  }, [onClose, busy]);
  useEffect(() => {
    if (!open) return;
    const previous =
      returnFocus?.current ??
      (document.activeElement instanceof HTMLElement ? document.activeElement : null);
    const oldOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const background: HTMLElement[] = [];
    for (
      let node = dialogRef.current?.parentElement;
      node && node !== document.body;
      node = node.parentElement
    ) {
      for (const sibling of Array.from(node.parentElement?.children ?? [])) {
        if (sibling !== node && sibling instanceof HTMLElement && !sibling.inert) {
          sibling.inert = true;
          background.push(sibling);
        }
      }
    }
    const focusFirst = () => {
      const first =
        initialFocus?.current ??
        dialogRef.current?.querySelector<HTMLElement>(
          'input:not([disabled]),select:not([disabled]),textarea:not([disabled])'
        ) ??
        dialogRef.current?.querySelector<HTMLElement>('button:not([disabled])');
      (first ?? dialogRef.current)?.focus();
    };
    focusFirst();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        if (!busyRef.current) onCloseRef.current();
        return;
      }
      if (event.key !== 'Tab') return;
      const focusable = Array.from(
        dialogRef.current?.querySelectorAll<HTMLElement>(
          'button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),a[href],[tabindex]:not([tabindex="-1"])'
        ) ?? []
      ).filter(element => element.getClientRects().length > 0);
      if (!focusable.length) {
        event.preventDefault();
        dialogRef.current?.focus();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (!dialogRef.current?.contains(document.activeElement)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
      } else if (
        event.shiftKey &&
        (document.activeElement === first || document.activeElement === dialogRef.current)
      ) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.body.style.overflow = oldOverflow;
      background.forEach(element => {
        element.inert = false;
      });
      if (previous?.isConnected) previous.focus();
    };
  }, [open, dialogRef, initialFocus, returnFocus]);
}

export function FocusedDialog({
  title,
  description,
  children,
  onClose,
  busy = false,
}: {
  title: string;
  description?: string;
  children: ReactNode;
  onClose: () => void;
  busy?: boolean;
}) {
  const id = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  useDialogFocus(dialogRef, onClose, busy);
  return (
    <div
      className="ss-dialog-backdrop"
      onMouseDown={event => {
        if (event.target === event.currentTarget && !busy) onClose();
      }}
    >
      <div
        ref={dialogRef}
        className="ss-dialog-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${id}-title`}
        aria-describedby={description ? `${id}-description` : undefined}
        tabIndex={-1}
      >
        <div className="ss-dialog-head">
          <div>
            <h2 id={`${id}-title`}>{title}</h2>
            {description ? <p id={`${id}-description`}>{description}</p> : null}
          </div>
          <button
            type="button"
            aria-label="Close dialog"
            disabled={busy}
            className="ss-dialog-dismiss"
            onClick={onClose}
          >
            ×
          </button>
        </div>
        <div className="ss-dialog-body">{children}</div>
      </div>
    </div>
  );
}
export function ConfirmationDialog({
  title,
  description,
  confirmText = 'Confirm',
  intent = 'danger',
  busy = false,
  onCancel,
  onConfirm,
}: {
  title: string;
  description: string;
  confirmText?: string;
  intent?: 'primary' | 'danger';
  busy?: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  return (
    <FocusedDialog title={title} description={description} busy={busy} onClose={onCancel}>
      <div className="ss-dialog-actions">
        <TableButton type="button" variant="secondary" onClick={onCancel} disabled={busy}>
          Cancel
        </TableButton>
        <TableButton type="button" variant={intent} onClick={onConfirm} disabled={busy}>
          {busy ? 'Working…' : confirmText}
        </TableButton>
      </div>
    </FocusedDialog>
  );
}
