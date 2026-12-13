'use client';

import Link from 'next/link';
import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { useManagerAuth } from '@/features/auth/manager-auth-provider';
import { canManage } from '@/features/workspace/workspace-access.ts';
import { createManagementAgentClient, type ManagementReply } from './management-client.ts';
import type { SupportRequest } from '@/features/support/support-client.ts';
import { TextareaField } from '@/components/forms';

const prompts = ['Review stock alerts', 'Show pending orders', 'Show open support requests'];

function AgentConversation({
  request,
  supportOnly = false,
}: {
  request: SupportRequest;
  supportOnly?: boolean;
}) {
  const send = useMemo(
    () => createManagementAgentClient(request, supportOnly),
    [request, supportOnly]
  );
  const [draft, setDraft] = useState('');
  const [turns, setTurns] = useState<{ question: string; reply: ManagementReply }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const gate = useRef(false);
  const mounted = useRef(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  useEffect(() => {
    end.current?.scrollIntoView({ block: 'nearest' });
  }, [turns, busy]);
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (gate.current || draft.trim().length < 3) return;
    const question = draft.trim();
    gate.current = true;
    setBusy(true);
    setError('');
    try {
      const reply = await send(question);
      if (!mounted.current) return;
      setTurns(current => [...current.slice(-9), { question, reply }]);
      setDraft('');
    } catch (error) {
      if (mounted.current) {
        setError(
          error instanceof Error ? error.message : 'The agent could not answer this request.'
        );
      }
    } finally {
      gate.current = false;
      if (mounted.current) setBusy(false);
    }
  };
  return (
    <section
      className="ss-support-workspace ss-management-agent"
      aria-labelledby="management-agent-heading"
    >
      <div className="ss-support-heading">
        <div>
          <h1 id="management-agent-heading">
            SmartStock {supportOnly ? 'support' : 'management'} agent
          </h1>
          <p>
            {supportOnly
              ? 'Review open customer requests and follow their source links. Reply through the support workspace.'
              : 'Ask about stock, orders, and customer support. Review the returned records before taking action.'}
          </p>
        </div>
      </div>
      <div className="ss-agent-prompts" aria-label="Suggested questions">
        {(supportOnly ? ['Show open support requests'] : prompts).map(prompt => (
          <button key={prompt} type="button" disabled={busy} onClick={() => setDraft(prompt)}>
            {prompt}
          </button>
        ))}
      </div>
      <div
        className="ss-agent-transcript"
        role="log"
        aria-label="Management conversation"
        aria-live="polite"
        aria-relevant="additions"
      >
        {turns.map((turn, index) => (
          <article className="ss-support-card" key={index}>
            <h2 className="ss-agent-question">{turn.question}</h2>
            <p className="ss-agent-answer">{turn.reply.answer}</p>
            {turn.reply.tools_used.length > 0 && (
              <p className="ss-agent-source">
                Source · {turn.reply.tools_used.map(tool => tool.replaceAll('_', ' ')).join(', ')}
                {turn.reply.response_mode === 'grounded_fallback' ? ' · Application summary' : ''}
              </p>
            )}
            <ul className="ss-agent-records">
              {turn.reply.records.map((record, i) => (
                <li key={`${record.href}:${i}`}>
                  <Link href={record.href}>
                    <strong>{record.title}</strong>
                    <span>{record.detail}</span>
                    <span>Review record →</span>
                  </Link>
                </li>
              ))}
            </ul>
            {turn.reply.total_records > turn.reply.records.length && (
              <p>
                Showing {turn.reply.records.length} of {turn.reply.total_records} matching records.
              </p>
            )}
          </article>
        ))}
        {busy && <p role="status">Checking authorized application records…</p>}
        <div ref={end} />
      </div>
      {error && (
        <p className="alert alert-danger" role="alert">
          {error}
        </p>
      )}
      <form className="ss-support-card" onSubmit={submit}>
        <TextareaField
          id="management-agent-question"
          label="Ask SmartStock"
          value={draft}
          onChange={event => setDraft(event.target.value)}
          minLength={3}
          maxLength={1200}
          required
          rows={3}
          disabled={busy}
        />
        <button
          className="btn btn-primary"
          type="submit"
          disabled={busy || draft.trim().length < 3}
        >
          {busy ? 'Checking…' : 'Ask agent'}
        </button>
      </form>
    </section>
  );
}

export function ManagementAgent({ supportOnly = false }: { supportOnly?: boolean }) {
  const { user, permissions, session } = useManagerAuth();
  if (
    !canManage(user, permissions, supportOnly ? 'assistant.support.use' : 'assistant.manager.use')
  ) {
    return <p role="alert">Assistant access is required.</p>;
  }
  return (
    <AgentConversation
      key={`${user?.id}:${permissions.join('|')}:${supportOnly}`}
      request={session.request}
      supportOnly={supportOnly}
    />
  );
}
