'use client';

import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { FormField, SelectField, TextareaField } from '@/components/forms';
import {
  createSupportClient,
  TICKET_STATUSES,
  type SupportPage,
  type SupportRequest,
  type Ticket,
  type TicketDetail,
  type TicketStatus,
} from './support-client.ts';

const label = (value: string) => value.replaceAll('_', ' ');
const errorMessage = (error: unknown) =>
  error instanceof Error ? error.message : 'The request could not be completed.';

export function SupportWorkspace({
  request,
  staff = false,
  initialTicketId = null,
  canReply = true,
  canUpdate = true,
  canNote = true,
}: {
  request: SupportRequest;
  staff?: boolean;
  initialTicketId?: number | null;
  canReply?: boolean;
  canUpdate?: boolean;
  canNote?: boolean;
}) {
  const api = useMemo(() => createSupportClient(request, staff), [request, staff]);
  const [list, setList] = useState<SupportPage<Ticket> | null>(null);
  const [selected, setSelected] = useState<number | null>(initialTicketId);
  const [detail, setDetail] = useState<TicketDetail | null>(null);
  const [offset, setOffset] = useState(0);
  const [filter, setFilter] = useState('');
  const [reload, setReload] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [notice, setNotice] = useState('');
  const [subject, setSubject] = useState('');
  const [orderId, setOrderId] = useState('');
  const [message, setMessage] = useState('');
  const [reply, setReply] = useState('');
  const [internal, setInternal] = useState(false);
  const [nextStatus, setNextStatus] = useState<TicketStatus>('open');
  const gate = useRef(false);
  const mounted = useRef(false);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  useEffect(() => {
    let active = true;
    Promise.allSettled([
      api.list(offset, filter),
      selected === null ? Promise.resolve(null) : api.detail(selected),
    ])
      .then(([page, ticket]) => {
        if (!active) return;
        setList(page.status === 'fulfilled' ? page.value : null);
        setDetail(ticket.status === 'fulfilled' ? ticket.value : null);
        const failure =
          page.status === 'rejected'
            ? page.reason
            : ticket.status === 'rejected'
              ? ticket.reason
              : null;
        setError(failure ? errorMessage(failure) : '');
        if (page.status === 'fulfilled' && ticket.status === 'fulfilled') setUncertain(false);
        if (ticket.status === 'fulfilled' && ticket.value) {
          setNextStatus(ticket.value.ticket.status);
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [api, offset, filter, selected, reload]);

  const refresh = () => {
    setLoading(true);
    setReload(value => value + 1);
  };
  const mutate = useCallback(
    async (operation: () => Promise<TicketDetail>, success: string) => {
      if (gate.current || uncertain || loading) return;
      gate.current = true;
      setBusy(true);
      setError('');
      setNotice('');
      try {
        const result = await operation();
        if (!mounted.current) return;
        setSelected(result.ticket.id);
        setDetail(result);
        setReply('');
        setNextStatus(result.ticket.status);
        setNotice(success);
        setLoading(true);
        setReload(value => value + 1);
      } catch (error) {
        if (!mounted.current) return;
        setError(errorMessage(error));
        if (
          error instanceof TypeError ||
          (typeof error === 'object' &&
            error !== null &&
            'status' in error &&
            typeof error.status === 'number' &&
            (error.status === 0 || error.status >= 500))
        ) {
          setUncertain(true);
          setNotice(
            'The outcome could not be confirmed. Refresh the requests before submitting again.'
          );
        }
      } finally {
        gate.current = false;
        if (mounted.current) setBusy(false);
      }
    },
    [loading, uncertain]
  );

  const create = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const id = orderId ? Number(orderId) : null;
    if (id !== null && (!Number.isSafeInteger(id) || id < 1)) {
      setError('Enter a valid order ID.');
      return;
    }
    void mutate(async () => {
      const result = await api.create(subject.trim(), message.trim(), id);
      if (mounted.current) {
        setSubject('');
        setMessage('');
        setOrderId('');
      }
      return result;
    }, 'Support request created.');
  };
  const select = (id: number | null) => {
    if (busy) return;
    setSelected(id);
    setDetail(null);
    setReply('');
    setInternal(false);
    setLoading(true);
    setNotice('');
  };
  const disabled = busy || loading || uncertain;

  return (
    <section className="ss-support-workspace" aria-labelledby="support-heading">
      <div className="ss-support-heading">
        <div>
          <h1 id="support-heading">{staff ? 'Customer support' : 'Support requests'}</h1>
          <p>
            {staff
              ? 'Read customer requests, reply, and track their resolution.'
              : 'Ask for help with shopping, deliveries, or an order.'}
          </p>
        </div>
        <button
          className="btn btn-outline-secondary"
          type="button"
          disabled={busy}
          onClick={refresh}
        >
          Refresh
        </button>
      </div>
      {error && (
        <p className="alert alert-danger" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <p className="alert alert-info" role="status">
          {notice}
        </p>
      )}
      {loading && <p role="status">Loading support requests…</p>}
      <div className="ss-support-columns" aria-busy={busy || loading}>
        <aside className="ss-support-card" aria-label="Requests">
          <SelectField
            id="support-filter"
            label="Status"
            value={filter}
            disabled={busy}
            onChange={event => {
              setFilter(event.target.value);
              setOffset(0);
              setLoading(true);
            }}
          >
            <option value="">All statuses</option>
            {TICKET_STATUSES.map(status => (
              <option key={status} value={status}>
                {label(status)}
              </option>
            ))}
          </SelectField>
          {!staff && (
            <button
              className="btn btn-primary"
              type="button"
              disabled={busy}
              onClick={() => select(null)}
            >
              New request
            </button>
          )}
          <ul className="ss-support-list">
            {list?.items.map(ticket => (
              <li key={ticket.id}>
                <button
                  type="button"
                  disabled={busy}
                  aria-pressed={selected === ticket.id}
                  onClick={() => select(ticket.id)}
                >
                  <strong>{ticket.subject}</strong>
                  <span>
                    {ticket.ticket_number} · {label(ticket.status)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {list?.items.length === 0 && <p>No requests match this filter.</p>}
          {list && (
            <nav className="ss-support-pagination" aria-label="Request pages">
              <button
                type="button"
                disabled={busy || loading || offset === 0}
                onClick={() => {
                  setOffset(Math.max(0, offset - 20));
                  setLoading(true);
                }}
              >
                Previous
              </button>
              <span>{list.total} requests</span>
              <button
                type="button"
                disabled={busy || loading || offset + 20 >= list.total}
                onClick={() => {
                  setOffset(offset + 20);
                  setLoading(true);
                }}
              >
                Next
              </button>
            </nav>
          )}
        </aside>
        <div className="ss-support-card">
          {selected === null ? (
            staff ? (
              <p>Select a request to read the conversation.</p>
            ) : (
              <form onSubmit={create}>
                <h2>New support request</h2>
                <FormField
                  id="support-subject"
                  label="Subject"
                  value={subject}
                  onChange={event => setSubject(event.target.value)}
                  required
                  minLength={3}
                  maxLength={180}
                  disabled={busy}
                />
                <FormField
                  id="support-order"
                  label="Order ID (optional)"
                  type="number"
                  min={1}
                  step={1}
                  value={orderId}
                  onChange={event => setOrderId(event.target.value)}
                  disabled={busy}
                />
                <TextareaField
                  id="support-message"
                  label="How can we help?"
                  value={message}
                  onChange={event => setMessage(event.target.value)}
                  required
                  minLength={3}
                  maxLength={4000}
                  rows={6}
                  disabled={busy}
                />
                <button className="btn btn-primary" type="submit" disabled={disabled}>
                  {busy ? 'Sending…' : 'Send request'}
                </button>
              </form>
            )
          ) : (
            detail?.ticket.id === selected && (
              <>
                <h2>{detail.ticket.subject}</h2>
                <p>
                  {detail.ticket.ticket_number} · {label(detail.ticket.status)}
                </p>
                {detail.total_messages > detail.messages.length && (
                  <p>
                    Showing the latest {detail.messages.length} of {detail.total_messages} messages.
                  </p>
                )}
                <div className="ss-support-messages" aria-label="Conversation">
                  {detail.messages.map(item => (
                    <article key={item.id} className={item.internal ? 'is-internal' : ''}>
                      <header>
                        <strong>
                          {item.from_staff ? 'Support team' : 'Customer'}
                          {item.internal ? ' · Internal note' : ''}
                        </strong>
                        <time dateTime={item.created_at}>
                          {new Date(item.created_at).toLocaleString()}
                        </time>
                      </header>
                      <p>{item.body}</p>
                    </article>
                  ))}
                </div>
                {staff && canUpdate && (
                  <form
                    className="ss-support-status"
                    onSubmit={event => {
                      event.preventDefault();
                      void mutate(
                        () => api.update(selected, nextStatus),
                        'Request status updated.'
                      );
                    }}
                  >
                    <SelectField
                      id="support-status"
                      label="Request status"
                      value={nextStatus}
                      disabled={disabled}
                      onChange={event => setNextStatus(event.target.value as TicketStatus)}
                    >
                      {TICKET_STATUSES.map(status => (
                        <option key={status} value={status}>
                          {label(status)}
                        </option>
                      ))}
                    </SelectField>
                    <button
                      className="btn btn-outline-secondary"
                      type="submit"
                      disabled={disabled || nextStatus === detail.ticket.status}
                    >
                      Update status
                    </button>
                  </form>
                )}
                {detail.ticket.status !== 'closed' && canReply && (
                  <form
                    onSubmit={event => {
                      event.preventDefault();
                      void mutate(
                        () => api.reply(selected, reply.trim(), internal),
                        internal ? 'Internal note added.' : 'Reply sent.'
                      );
                    }}
                  >
                    <TextareaField
                      id="support-reply"
                      label={internal ? 'Internal note' : 'Reply'}
                      value={reply}
                      onChange={event => setReply(event.target.value)}
                      required
                      minLength={1}
                      maxLength={4000}
                      rows={4}
                      disabled={disabled}
                    />
                    {staff && canNote && (
                      <label className="ss-support-check">
                        <input
                          type="checkbox"
                          checked={internal}
                          onChange={event => setInternal(event.target.checked)}
                          disabled={disabled}
                        />{' '}
                        Internal staff note
                      </label>
                    )}
                    <button
                      className="btn btn-primary"
                      type="submit"
                      disabled={disabled || !reply.trim()}
                    >
                      {busy ? 'Sending…' : internal ? 'Add internal note' : 'Send reply'}
                    </button>
                  </form>
                )}
              </>
            )
          )}
        </div>
      </div>
    </section>
  );
}
