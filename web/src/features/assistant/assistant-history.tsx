'use client';
import { useEffect, useRef, type ReactNode } from 'react';
import { type ConversationSummary, formatAssistantDate } from './assistant-client.ts';

type Props = {
  items: ConversationSummary[];
  selectedId: number | null;
  loading: boolean;
  error: string;
  moreError: string;
  canMore: boolean;
  loadingMore: boolean;
  busy: boolean;
  deleteBlocked: boolean;
  deletingId: number | null;
  onOpen: (id: number | null) => void;
  onDelete: (entry: ConversationSummary) => void;
  onMore: () => void;
  onRetry: () => void;
};
export function AssistantHistory({
  items,
  selectedId,
  loading,
  error,
  moreError,
  canMore,
  loadingMore,
  busy,
  deleteBlocked,
  deletingId,
  onOpen,
  onDelete,
  onMore,
  onRetry,
}: Props) {
  return (
    <div className="ss-chat-history-inner">
      <button
        type="button"
        className="ss-chat-primary"
        disabled={busy}
        onClick={() => onOpen(null)}
      >
        ＋ New conversation
      </button>
      <h3>Recent conversations</h3>
      {loading && items.length === 0 ? (
        <div className="ss-chat-history-skeleton" role="status">
          <span>Loading conversations…</span>
          <i />
          <i />
          <i />
        </div>
      ) : null}
      {error ? (
        <div role="alert" className="ss-chat-inline-error">
          <p>{error}</p>
          <button
            type="button"
            className="ss-chat-secondary"
            disabled={busy || loading}
            onClick={onRetry}
          >
            Retry history
          </button>
        </div>
      ) : null}
      {!loading && !error && items.length === 0 ? (
        <p className="ss-chat-muted">No saved conversations yet.</p>
      ) : null}
      <ul className="ss-chat-conversation-list">
        {items.map(entry => (
          <li key={entry.id} className={entry.id === selectedId ? 'is-current' : ''}>
            <button
              type="button"
              className="ss-chat-conversation"
              aria-current={entry.id === selectedId ? 'page' : undefined}
              disabled={busy}
              onClick={() => onOpen(entry.id)}
            >
              <strong>{entry.title}</strong>
              <span>
                {formatAssistantDate(entry.last_message_at)} · {entry.message_count} messages
              </span>
            </button>
            <button
              type="button"
              className="ss-chat-delete"
              aria-label={`Delete conversation: ${entry.title}`}
              disabled={busy || deleteBlocked || loading || !!error}
              onClick={() => onDelete(entry)}
            >
              {deletingId === entry.id ? (
                'Deleting…'
              ) : (
                <svg
                  aria-hidden="true"
                  viewBox="0 0 24 24"
                  width="18"
                  height="18"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.7"
                >
                  <path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 10v7m4-7v7" />
                </svg>
              )}
            </button>
          </li>
        ))}
      </ul>
      {moreError ? (
        <p className="ss-chat-inline-error" role="alert">
          {moreError}
        </p>
      ) : null}
      {canMore ? (
        <button
          type="button"
          className="ss-chat-secondary"
          disabled={busy || loadingMore || loading || !!error}
          onClick={onMore}
        >
          {loadingMore ? 'Loading…' : 'Load older conversations'}
        </button>
      ) : null}
    </div>
  );
}
/** Native modal isolates background and restores focus to the opening control. */
export function AssistantHistoryDrawer({
  children,
  onClose,
}: {
  children: ReactNode;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const overflow = document.body.style.overflow;
    dialog.showModal();
    document.body.style.overflow = 'hidden';
    return () => {
      dialog.close();
      document.body.style.overflow = overflow;
      if (previous?.isConnected) previous.focus();
    };
  }, []);
  useEffect(() => {
    const desktop = window.matchMedia('(min-width: 901px)');
    const close = () => {
      if (desktop.matches) onClose();
    };
    desktop.addEventListener('change', close);
    close();
    return () => desktop.removeEventListener('change', close);
  }, [onClose]);
  return (
    <dialog
      ref={ref}
      className="ss-chat-drawer"
      aria-labelledby="ss-chat-drawer-title"
      onCancel={event => {
        event.preventDefault();
        onClose();
      }}
      onClick={event => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="ss-chat-drawer-body">
        <header>
          <h2 id="ss-chat-drawer-title">Conversation history</h2>
          <button
            type="button"
            className="ss-chat-secondary"
            onClick={onClose}
            aria-label="Close conversation history"
          >
            ×
          </button>
        </header>
        {children}
      </div>
    </dialog>
  );
}
