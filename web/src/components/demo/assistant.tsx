'use client';
import { useState } from 'react';
import { ROLES, type DemoState, type DemoView } from '@/lib/demo/model';
import { demoAction } from '@/lib/demo/store';
import { Badge, Field, Panel } from './shared';

export function DemoAssistant({
  state: s,
  go
}: {
  state: DemoState;
  go: (view: DemoView) => void;
}) {
  const [draft, setDraft] = useState('');
  const messages = s.chats[s.role] || [];
  const prompts =
    s.role === 'customer'
      ? ['Breakfast ideas under ৳200', 'Track my latest order', 'How do cancellations work?']
      : s.role === 'support'
        ? ['Show open support requests', 'Can I access inventory?']
        : ['What should we reorder?', 'Show order and sales totals'];
  const send = (text: string) => {
    if (demoAction({ type: 'chat', text })) setDraft('');
  };
  return (
    <div className="demo-two-column demo-agent-layout">
      <Panel
        title={s.role === 'customer' ? 'Your shopping assistant' : `${ROLES[s.role]} assistant`}
        description="Simulated assistant · replies use demo rules and the current sample records. No external AI model is connected."
      >
        <div className="demo-agent-intro">
          <span className="demo-agent-mark" aria-hidden="true">
            ✦
          </span>
          <div>
            <h3>A useful answer starts with a source.</h3>
            <p>Try a suggestion or ask about a demo product, order or store policy.</p>
          </div>
        </div>
        <div className="demo-prompt-list">
          {prompts.map((q) => (
            <button className="demo-button" onClick={() => send(q)} key={q}>
              {q} ↗
            </button>
          ))}
        </div>
        <div
          className="demo-chat"
          role="log"
          aria-live="polite"
          aria-label="Demo assistant conversation"
        >
          {messages.map((m) => (
            <article key={m.id} className={`demo-chat-message demo-chat-${m.by}`}>
              <strong>{m.by === 'user' ? 'You' : 'SmartStock demo assistant'}</strong>
              <p>{m.text}</p>
              {m.sources.length > 0 && (
                <div className="demo-source-list">
                  <span>Sources used</span>
                  {m.sources.map((source) => (
                    <button
                      key={source.label}
                      className="demo-text-button"
                      onClick={() => go(source.view)}
                    >
                      {source.label} ↗
                    </button>
                  ))}
                </div>
              )}
              {m.by === 'assistant' && <small>Simulated reply · no external model call</small>}
            </article>
          ))}
        </div>
        <form
          className="demo-chat-form"
          onSubmit={(e) => {
            e.preventDefault();
            send(draft);
          }}
        >
          <Field label="Ask demo assistant">
            <textarea
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              maxLength={1200}
              placeholder="Ask about the sample store…"
              rows={3}
              required
            />
          </Field>
          <div className="demo-record-top">
            <small className="demo-muted">{draft.length}/1,200 · sample details only</small>
            <button className="demo-button demo-primary" disabled={!draft.trim()}>
              Send demo message
            </button>
          </div>
        </form>
      </Panel>
      <div>
        <Panel title="What you can try">
          <div className="demo-feature-note">
            <Badge tone="good">Grounded in demo records</Badge>
            <p>
              Change stock, place an order or publish a help article, then ask again. The answers
              use the updated sample data.
            </p>
          </div>
          <div className="demo-feature-note">
            <Badge>Role-aware responses</Badge>
            <p>
              Support staff can use tickets and guidance. Inventory staff can use stock records.
              Customer order answers stay within the sample customer account.
            </p>
          </div>
          <div className="demo-feature-note">
            <Badge tone="warning">Human-confirmed actions</Badge>
            <p>
              The assistant cannot place orders, change prices, issue refunds or modify inventory.
              Use the visible demo controls for those actions.
            </p>
          </div>
        </Panel>
        <Panel title="Real AI integration">
          <p>
            The full application includes provider-backed AI and authorized backend tools. This
            dedicated demo illustrates those flows without credentials, a database, or usage
            charges.
          </p>
        </Panel>
      </div>
    </div>
  );
}
