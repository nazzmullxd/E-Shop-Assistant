'use client';
import type { FormEvent } from 'react';
export function AssistantComposer({
  draft,
  onChange,
  onSend,
  disabled,
  pending,
  blockedReason,
}: {
  draft: string;
  onChange: (value: string) => void;
  onSend: (event: FormEvent<HTMLFormElement>) => void;
  disabled: boolean;
  pending: boolean;
  blockedReason?: string;
}) {
  return (
    <form className="ss-chat-composer" onSubmit={onSend}>
      <label htmlFor="assistant-message">Your message</label>
      <div className="ss-chat-input-row">
        <textarea
          id="assistant-message"
          name="message"
          rows={2}
          maxLength={1200}
          minLength={3}
          required
          value={draft}
          disabled={disabled}
          aria-describedby="ss-chat-composer-help ss-chat-count"
          placeholder="Ask about products, delivery or your orders…"
          onChange={event => onChange(event.target.value)}
        />
        <button
          type="submit"
          className="ss-chat-primary"
          disabled={disabled || draft.trim().length < 3}
        >
          {pending ? 'Sending…' : 'Send'} <span aria-hidden="true">↑</span>
        </button>
      </div>
      <div className="ss-chat-composer-meta">
        <span id="ss-chat-composer-help">
          {blockedReason ||
            'Read-only assistant · Cannot place orders, change addresses or edit inventory.'}
        </span>
        <span id="ss-chat-count">{draft.length}/1200</span>
      </div>
    </form>
  );
}
