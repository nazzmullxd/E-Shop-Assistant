'use client';

import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from 'react';
import { useCustomerAuth } from '@/features/auth/auth-provider';
import { formatPrice } from '@/features/catalog/catalog-client.ts';
import {
  createAssistantClient,
  conversationIdFromQuery,
  formatAssistantDate,
  normalizeAssistantMessage,
  orderSourceId,
  type AssistantReply,
  type ConversationDetail,
  type ConversationList,
  type ConversationSummary,
  assistantPrompts,
  confirmedReplyMessage,
  isUncertainAssistantMutation,
} from './assistant-client.ts';
import { Notice } from '@/components/states';
import { ConfirmationDialog } from '@/components/focused-dialog';
import { CustomerAccountLayout } from '@/features/account/customer-account-layout';
import { AssistantHistory, AssistantHistoryDrawer } from './assistant-history';
import { AssistantComposer } from './assistant-composer';

type View = { ownerId: number; list: ConversationList; nextOffset: number };
type OwnedDetail = {
  ownerId: number;
  selectedId: number | null;
  detail: ConversationDetail | null;
};
type RecentReply = {
  ownerId: number;
  conversationId: number;
  reply: AssistantReply;
  message: string;
  previousIds: number[];
};
type PendingMessage = { ownerId: number; selectedId: number | null; message: string };
type Uncertain = { kind: 'send' | 'delete'; selectedId: number | null; reviewed: boolean };
const PAGE_SIZE = 20;
function errorMessage(error: unknown, action: 'read' | 'send' | 'delete') {
  const e = error as { status?: number; code?: string; message?: string };
  if (e?.status === 403 || e?.status === 404) {
    return 'This conversation is unavailable for your account or no longer exists.';
  }
  if (e?.status === 429) {
    return 'The assistant request limit has been reached. Try again after the server limit resets.';
  }
  if (e?.status === 409) {
    return e.message || 'This conversation has reached its limit. Start a new conversation.';
  }
  if (action === 'send' && (e?.status === 0 || e?.code === 'NETWORK_ERROR')) {
    return 'The request outcome is uncertain. Check your conversation history before sending again to avoid duplicates.';
  }
  if (e?.status === 401) return 'Please sign in again to continue.';
  return action === 'send'
    ? 'Message could not be confirmed. Check conversation history before retrying.'
    : action === 'delete'
      ? 'Deletion was not confirmed. Refresh the list before retrying.'
      : 'Could not load your conversations. Please retry.';
}
function statusCopy(reply: AssistantReply) {
  if (reply.provider_status === 'blocked') {
    return 'A safety check prevented a provider-generated reply; a backend response is shown instead.';
  }
  if (reply.response_mode === 'grounded_fallback' && reply.provider_status === 'unavailable') {
    return 'The AI provider was unavailable; FastAPI returned grounded guidance.';
  }
  if (reply.response_mode === 'grounded_fallback') {
    return 'Grounded guidance from the SmartStock backend.';
  }
  return 'Provider response checked and grounded by the SmartStock backend.';
}
function LatestDetails({ reply }: { reply: AssistantReply }) {
  const linkedOrderId = orderSourceId(reply);
  return (
    <div className="ss-chat-reply-details" aria-label="Latest assistant response details">
      <p>
        <Link href="/support">Contact customer support</Link>
      </p>
      {reply.tools_used?.length ? (
        <p className="ss-chat-muted">Source tool · {reply.tools_used[0].replaceAll('_', ' ')}</p>
      ) : null}
      <p className="ss-chat-muted" role="status">
        {statusCopy(reply)}
      </p>
      {reply.products.length > 0 ? (
        <section aria-label="Backend recommended products">
          <h3 className="ss-chat-detail-title">Products returned by the catalog</h3>
          <div className="ss-chat-recommendations">
            {reply.products.map(product => (
              <article className="ss-chat-product" key={product.product_id}>
                <h4 className="ss-chat-detail-title">{product.name}</h4>
                <p className="ss-chat-muted">
                  {product.brand || product.category || 'Catalog product'}
                </p>
                {product.variants.slice(0, 3).map(variant => (
                  <p className="ss-chat-variant" key={variant.id}>
                    {variant.name} ·{' '}
                    {formatPrice(variant.price, variant.currency) ?? 'Price unavailable'} ·{' '}
                    {variant.is_available ? 'Available' : 'Unavailable'}
                  </p>
                ))}
                <Link
                  href={`/products/${encodeURIComponent(product.slug)}`}
                  className="ss-chat-secondary"
                  aria-label={`View ${product.name}`}
                >
                  View product
                </Link>
              </article>
            ))}
          </div>
        </section>
      ) : null}
      {reply.order ? (
        <section className="ss-chat-order" aria-label="Backend order summary">
          <strong>Order {reply.order.order_number}</strong>
          <div>
            Status: {reply.order.status.replaceAll('_', ' ')} · Payment:{' '}
            {reply.order.payment_status.replaceAll('_', ' ')}
          </div>
          <div>
            Total: {formatPrice(reply.order.total_amount, reply.order.currency) ?? 'Unavailable'}
          </div>
          {linkedOrderId ? (
            <Link href={`/orders/${linkedOrderId}`} className="ss-chat-secondary">
              View order details and tracking
            </Link>
          ) : null}
        </section>
      ) : null}
      {reply.sources.length > 0 ? (
        <section aria-label="Backend knowledge and catalog sources">
          <h3 className="ss-chat-detail-title">Sources supplied by SmartStock</h3>
          <ul className="ss-chat-sources">
            {reply.sources.map((source, index) => (
              <li key={`${source.source_type}-${source.source_id ?? 'none'}-${index}`}>
                {source.title}{' '}
                <span className="ss-chat-muted">({source.source_type.replaceAll('_', ' ')})</span>
              </li>
            ))}
          </ul>
          <p className="ss-chat-muted">
            Source titles identify backend retrieval results; they are not independently verified
            external citations.
          </p>
        </section>
      ) : null}
      {reply.daily_requests_remaining !== null || reply.hourly_requests_remaining !== null ? (
        <p className="ss-chat-muted">
          {reply.hourly_requests_remaining !== null
            ? `Hourly requests remaining: ${reply.hourly_requests_remaining}. `
            : ''}
          {reply.daily_requests_remaining !== null
            ? `Daily requests remaining: ${reply.daily_requests_remaining}.`
            : ''}
        </p>
      ) : null}
    </div>
  );
}

function MessageBubble({
  role,
  content,
  date,
  fallback = false,
  pending = false,
  children,
}: {
  role: 'user' | 'assistant';
  content: string;
  date?: string;
  fallback?: boolean;
  pending?: boolean;
  children?: ReactNode;
}) {
  return (
    <article className={`ss-chat-message ${role === 'user' ? 'is-user' : 'is-assistant'}`}>
      <div className="ss-chat-message-meta">
        <span className="ss-chat-avatar" aria-hidden="true">
          {role === 'user' ? 'Y' : 'S'}
        </span>
        <strong>{role === 'user' ? 'You' : 'SmartStock assistant'}</strong>
        {date ? <time dateTime={date}>{formatAssistantDate(date)}</time> : null}
        {fallback ? <span>Grounded fallback</span> : null}
        {pending ? <span>Not yet confirmed</span> : null}
      </div>
      <div className="ss-chat-bubble">
        <p>{content}</p>
        {children}
      </div>
    </article>
  );
}

export function AssistantPanel() {
  const { session, user } = useCustomerAuth();
  const router = useRouter();
  const search = useSearchParams();
  const selectedId = conversationIdFromQuery(search.get('conversation_id'));
  const ownerId = user?.id ?? null;
  const client = useMemo(() => createAssistantClient(session.request), [session]);
  const [view, setView] = useState<View | null>(null);
  const [ownedDetail, setOwnedDetail] = useState<OwnedDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreError, setMoreError] = useState('');
  const [listError, setListError] = useState('');
  const [readError, setReadError] = useState('');
  const [actionError, setActionError] = useState('');
  const [notice, setNotice] = useState('');
  const [draftState, setDraftState] = useState<{ selectedId: number | null; text: string }>({
    selectedId,
    text: '',
  });
  const draft = draftState.selectedId === selectedId ? draftState.text : '';
  const setDraft = (text: string) => setDraftState({ selectedId, text });
  const [latest, setLatest] = useState<RecentReply | null>(null);
  const [pendingMessage, setPendingMessage] = useState<PendingMessage | null>(null);
  const [action, setAction] = useState<'send' | number | null>(null);
  const pending = action === 'send';
  const deletingId = typeof action === 'number' ? action : null;
  const [deleteTarget, setDeleteTarget] = useState<ConversationSummary | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [uncertain, setUncertain] = useState<Uncertain | null>(null);
  const [navigationPending, setNavigationPending] = useState(false);
  const readEpoch = useRef(0);
  const actionBusy = useRef(false);
  const mounted = useRef(false);
  const currentOwner = useRef(ownerId);
  const currentSelection = useRef(selectedId);
  const transcriptRef = useRef<HTMLDivElement>(null);
  const nearBottom = useRef(true);
  const lastSelection = useRef<number | null | undefined>(undefined);
  useLayoutEffect(() => {
    currentOwner.current = ownerId;
    currentSelection.current = selectedId;
  }, [ownerId, selectedId]);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      readEpoch.current += 1;
    };
  }, []);

  const ownsResponse = useCallback(
    (owner: number | null) =>
      mounted.current && currentOwner.current === owner && session.snapshot().user?.id === owner,
    [session]
  );
  const isCurrentRead = useCallback(
    (epoch: number, owner: number | null, selection: number | null) =>
      ownsResponse(owner) && epoch === readEpoch.current && currentSelection.current === selection,
    [ownsResponse]
  );
  const refresh = useCallback(
    async (listOnlyReview = false) => {
      const epoch = ++readEpoch.current;
      setLoading(true);
      setListError('');
      setReadError('');
      setMoreError('');
      if (ownerId === null) {
        setView(null);
        setOwnedDetail(null);
        setLoading(false);
        return false;
      }
      const [listing, detail] = await Promise.allSettled([
        client.list(PAGE_SIZE, 0),
        selectedId !== null && selectedId !== -1
          ? client.detail(selectedId)
          : Promise.resolve(null),
      ]);
      if (!isCurrentRead(epoch, ownerId, selectedId)) return false;
      if (listing.status === 'fulfilled') {
        setView({ ownerId, list: listing.value, nextOffset: listing.value.items.length });
      } else {
        setListError(errorMessage(listing.reason, 'read'));
        if ([401, 403, 404].includes(listing.reason?.status)) setView(null);
      }
      if (detail.status === 'fulfilled') {
        setOwnedDetail({ ownerId, selectedId, detail: detail.value });
      } else {
        setReadError(errorMessage(detail.reason, 'read'));
        if ([401, 403, 404].includes(detail.reason?.status)) {
          setOwnedDetail(null);
          setLatest(previous => (previous?.conversationId === selectedId ? null : previous));
        }
      }
      setLoading(false);
      return (
        listing.status === 'fulfilled' &&
        (listOnlyReview ||
          detail.status === 'fulfilled' ||
          [403, 404].includes(detail.reason?.status))
      );
    },
    [client, ownerId, selectedId, isCurrentRead]
  );

  /* eslint-disable react-hooks/set-state-in-effect -- Synchronize navigation and conversation loading after the committed route changes. */
  useEffect(() => {
    setNavigationPending(false);
    setDrawerOpen(false);
    void refresh();
    return () => {
      readEpoch.current += 1;
    };
  }, [refresh]);
  /* eslint-enable react-hooks/set-state-in-effect */
  useEffect(() => {
    const onFocus = () => {
      if (
        !document.hidden &&
        !actionBusy.current &&
        !drawerOpen &&
        !deleteTarget &&
        !navigationPending
      ) {
        void refresh();
      }
    };
    window.addEventListener('focus', onFocus);
    return () => window.removeEventListener('focus', onFocus);
  }, [refresh, drawerOpen, deleteTarget, navigationPending]);
  const active = view?.ownerId === ownerId ? view : null;
  const scopedDetail =
    ownedDetail?.ownerId === ownerId && ownedDetail?.selectedId === selectedId ? ownedDetail : null;
  const detail = scopedDetail?.detail ?? null;
  const recent =
    latest?.ownerId === ownerId && latest.conversationId === selectedId ? latest : null;
  const shownPending =
    pendingMessage?.ownerId === ownerId && pendingMessage.selectedId === selectedId
      ? pendingMessage
      : null;
  const matched = confirmedReplyMessage(detail?.messages ?? [], recent);
  const canMore = !!active && active.nextOffset < active.list.total && active.nextOffset <= 10000;
  const busy = pending || deletingId !== null || navigationPending;
  const composerBlocked =
    busy ||
    loading ||
    !scopedDetail ||
    selectedId === -1 ||
    !!readError ||
    !!listError ||
    !!uncertain;
  const historyBlocked = busy || !!deleteTarget;
  const scrollToEnd = useCallback(() => {
    const node = transcriptRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, []);
  useEffect(() => {
    if (lastSelection.current !== selectedId) {
      lastSelection.current = selectedId;
      nearBottom.current = true;
    }
    if (nearBottom.current) scrollToEnd();
  }, [selectedId, detail, recent, shownPending, scrollToEnd]);

  async function loadMore() {
    if (!active || loading || loadingMore || actionBusy.current || !canMore || listError) return;
    const offset = active.nextOffset;
    const epoch = readEpoch.current;
    setLoadingMore(true);
    setMoreError('');
    try {
      const next = await client.list(PAGE_SIZE, offset);
      if (!isCurrentRead(epoch, ownerId, selectedId)) return;
      setView(previous => {
        if (!previous || previous.ownerId !== ownerId || previous.nextOffset !== offset) {
          return previous;
        }
        const seen = new Set(previous.list.items.map(item => item.id));
        return {
          ...previous,
          nextOffset: next.items.length ? offset + next.items.length : next.total,
          list: {
            ...next,
            offset: 0,
            items: [...previous.list.items, ...next.items.filter(item => !seen.has(item.id))],
          },
        };
      });
    } catch (error) {
      if (isCurrentRead(epoch, ownerId, selectedId)) setMoreError(errorMessage(error, 'read'));
    } finally {
      if (mounted.current) setLoadingMore(false);
    }
  }
  function openConversation(conversationId: number | null) {
    if (actionBusy.current || navigationPending) return;
    setDrawerOpen(false);
    if (conversationId === selectedId) return;
    setActionError('');
    setNotice('');
    setDraft('');
    setLatest(null);
    setNavigationPending(true);
    router.push(
      conversationId === null ? '/assistant' : `/assistant?conversation_id=${conversationId}`
    );
  }
  function requestDelete(entry: ConversationSummary) {
    if (actionBusy.current || busy || loading || uncertain || listError) return;
    setDrawerOpen(false);
    setDeleteTarget(entry);
  }
  function reportMutationFailure(
    error: unknown,
    kind: 'send' | 'delete',
    owner: number | null,
    selection: number | null
  ) {
    if (!ownsResponse(owner)) return;
    setActionError(errorMessage(error, kind));
    if (isUncertainAssistantMutation(error)) {
      setUncertain({ kind, selectedId: selection, reviewed: false });
    }
  }
  async function deleteConversation(entry: ConversationSummary) {
    if (
      actionBusy.current ||
      uncertain ||
      loading ||
      listError ||
      !active?.list.items.some(item => item.id === entry.id)
    ) {
      return;
    }
    actionBusy.current = true;
    setAction(entry.id);
    setActionError('');
    setNotice('');
    const actionOwner = ownerId;
    const actionSelected = selectedId;
    try {
      await client.remove(entry.id);
      if (!ownsResponse(actionOwner)) return;
      setLatest(previous => (previous?.conversationId === entry.id ? null : previous));
      setView(previous =>
        previous
          ? {
              ...previous,
              list: {
                ...previous.list,
                items: previous.list.items.filter(item => item.id !== entry.id),
                total: Math.max(0, previous.list.total - 1),
              },
            }
          : previous
      );
      setNotice('Conversation deleted.');
      requestAnimationFrame(() => {
        if (mounted.current) document.getElementById('ss-account-title')?.focus();
      });
      if (currentSelection.current === entry.id) {
        setOwnedDetail(null);
        setDraft('');
        setNavigationPending(true);
        router.replace('/assistant');
      } else if (currentSelection.current === actionSelected) {
        await refresh();
      }
    } catch (error) {
      reportMutationFailure(error, 'delete', actionOwner, actionSelected);
    } finally {
      actionBusy.current = false;
      if (mounted.current) {
        setAction(null);
        setDeleteTarget(null);
      }
    }
  }
  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (actionBusy.current || ownerId === null || composerBlocked) return;
    let normalized: string;
    try {
      normalized = normalizeAssistantMessage(draft);
    } catch (error) {
      setActionError((error as Error).message);
      return;
    }
    actionBusy.current = true;
    setAction('send');
    setActionError('');
    setNotice('');
    nearBottom.current = true;
    const actionOwner = ownerId;
    const actionSelected = selectedId;
    const previousIds = detail?.messages.map(item => item.id) ?? [];
    setPendingMessage({ ownerId: actionOwner, selectedId: actionSelected, message: normalized });
    try {
      const reply = await client.send(normalized, actionSelected);
      if (!ownsResponse(actionOwner)) return;
      if (currentSelection.current !== actionSelected) {
        setNotice(
          'A reply was saved in your previous conversation. Reopen it to read the transcript.'
        );
        return;
      }
      setLatest({
        ownerId: actionOwner,
        conversationId: reply.conversation_id,
        reply,
        message: normalized,
        previousIds,
      });
      setPendingMessage(null);
      setDraft('');
      if (actionSelected === null) {
        setNavigationPending(true);
        router.replace(`/assistant?conversation_id=${reply.conversation_id}`);
      } else {
        await refresh();
      }
    } catch (error) {
      reportMutationFailure(error, 'send', actionOwner, actionSelected);
    } finally {
      actionBusy.current = false;
      if (mounted.current) {
        setAction(null);
        setPendingMessage(null);
      }
    }
  }
  async function reviewOutcome() {
    if (!uncertain || busy || loading) return;
    // For a new send, the saved conversation ID is unknown: inspect the refreshed history.
    if (
      uncertain.kind === 'send' &&
      uncertain.selectedId !== null &&
      selectedId !== uncertain.selectedId
    ) {
      openConversation(uncertain.selectedId);
      return;
    }
    const outcome = uncertain;
    const ok = await refresh(outcome.kind === 'delete' || outcome.selectedId === null);
    if (mounted.current && ok) {
      setUncertain(previous => (previous === outcome ? { ...previous, reviewed: true } : previous));
    }
  }
  const historyProps = {
    items: active?.list.items ?? [],
    selectedId,
    loading,
    error: listError,
    moreError,
    canMore,
    loadingMore,
    busy: historyBlocked,
    deleteBlocked: !!uncertain,
    deletingId,
    onOpen: openConversation,
    onDelete: requestDelete,
    onMore: () => void loadMore(),
    onRetry: () => void refresh(),
  };
  const closeDrawer = useCallback(() => setDrawerOpen(false), []);
  const title = detail?.title ?? (selectedId === null ? 'New conversation' : 'Conversation');
  const limit =
    detail?.message_count !== undefined && detail.message_count > detail.messages.length;
  return (
    <CustomerAccountLayout
      active="assistant"
      eyebrow="SmartStock assistant"
      title="Shopping assistant"
      description="Find catalog products, explore delivery guidance and check your own orders."
      actions={
        <Link href="/products" className="ss-account-secondary">
          Browse products
        </Link>
      }
    >
      <div className="ss-chat-workspace">
        <aside className="ss-chat-sidebar" aria-label="Your conversations">
          <h2>Conversation history</h2>
          <AssistantHistory {...historyProps} />
          {active && active.list.total > 10020 ? (
            <p className="ss-chat-muted">
              The current API supports paging through the latest 10,020 conversations.
            </p>
          ) : null}
        </aside>
        <section className="ss-chat-main" aria-label="Assistant conversation">
          <header className="ss-chat-head">
            <div>
              <span className="ss-chat-muted">SmartStock · Read-only</span>
              <h2>{title}</h2>
              {detail ? (
                <p className="ss-chat-muted">
                  Updated {formatAssistantDate(detail.last_message_at)}
                </p>
              ) : null}
            </div>
            <div className="ss-chat-head-actions">
              <button
                className="ss-chat-secondary ss-chat-mobile-history"
                disabled={!!deleteTarget}
                type="button"
                aria-haspopup="dialog"
                aria-expanded={drawerOpen}
                onClick={() => setDrawerOpen(true)}
              >
                History
              </button>
              <button
                type="button"
                className="ss-chat-secondary"
                disabled={busy || loading || !!deleteTarget}
                onClick={() => void refresh()}
              >
                {loading ? 'Refreshing…' : 'Refresh'}
              </button>
            </div>
          </header>
          <div className="ss-chat-notices">
            {readError ? (
              <Notice tone="danger">
                {readError}{' '}
                <button
                  type="button"
                  className="ss-chat-secondary"
                  disabled={busy || loading}
                  onClick={() => void refresh()}
                >
                  Retry transcript
                </button>
              </Notice>
            ) : null}
            {listError ? (
              <Notice tone="warning">
                Conversation history could not be refreshed.{' '}
                <button
                  type="button"
                  className="ss-chat-secondary"
                  disabled={busy || loading}
                  onClick={() => void refresh()}
                >
                  Retry
                </button>
              </Notice>
            ) : null}
            {actionError ? <Notice tone="danger">{actionError}</Notice> : null}
            {notice ? <Notice tone="success">{notice}</Notice> : null}
            {uncertain ? (
              <Notice tone="warning">
                <p>
                  The previous {uncertain.kind === 'send' ? 'message' : 'deletion'} may have been
                  saved. Review the server history before another action. Nothing will be retried
                  automatically.
                </p>
                <div className="ss-chat-head-actions">
                  <button
                    type="button"
                    className="ss-chat-secondary"
                    disabled={busy || loading}
                    onClick={() => void reviewOutcome()}
                  >
                    {uncertain.kind === 'send' &&
                    uncertain.selectedId !== null &&
                    selectedId !== uncertain.selectedId
                      ? 'Open original conversation'
                      : 'Check latest history'}
                  </button>
                  {uncertain.reviewed ? (
                    <button
                      type="button"
                      className="ss-chat-secondary"
                      onClick={() => {
                        setUncertain(null);
                        setActionError('');
                        setNotice('History reviewed. You may continue.');
                      }}
                    >
                      I reviewed the history
                    </button>
                  ) : null}
                </div>
              </Notice>
            ) : null}
            {selectedId === -1 ? (
              <Notice tone="warning">
                Invalid conversation link. Select a conversation or start a new one.
              </Notice>
            ) : null}
          </div>
          <div
            ref={transcriptRef}
            className="ss-chat-transcript"
            role="log"
            aria-label="Conversation messages"
            aria-live="polite"
            aria-relevant="additions text"
            tabIndex={0}
            onScroll={event => {
              const node = event.currentTarget;
              nearBottom.current = node.scrollHeight - node.scrollTop - node.clientHeight < 96;
            }}
          >
            {loading && !scopedDetail ? (
              <div className="ss-chat-transcript-skeleton" role="status">
                <span>Loading transcript…</span>
                <i />
                <i />
                <i />
              </div>
            ) : null}
            {loading && scopedDetail ? (
              <p className="ss-chat-muted" role="status">
                Checking latest messages…
              </p>
            ) : null}
            {detail && !recent && detail.messages.length > 0 ? (
              <p className="ss-chat-muted">
                Saved transcript. Product and source cards are available only for the latest live
                reply.
              </p>
            ) : null}
            {limit && detail ? (
              <p className="ss-chat-muted">
                Showing the latest {detail.messages.length} of {detail.message_count} stored
                messages (backend history limit: 50).
              </p>
            ) : null}
            {!loading &&
            !readError &&
            scopedDetail &&
            !detail?.messages.length &&
            !recent &&
            !shownPending &&
            selectedId !== -1 ? (
              <div className="ss-chat-welcome">
                <span className="ss-chat-welcome-icon" aria-hidden="true">
                  ✦
                </span>
                <h3>How can I help you shop?</h3>
                <p>
                  Ask about products, delivery, store policies or your own orders. Choose a prompt
                  to start.
                </p>
                <div className="ss-chat-prompts">
                  {assistantPrompts.map(prompt => (
                    <button
                      type="button"
                      key={prompt.label}
                      disabled={composerBlocked}
                      onClick={() => {
                        setDraft(prompt.message);
                        document.getElementById('assistant-message')?.focus();
                      }}
                    >
                      {prompt.label}
                      <span aria-hidden="true">↗</span>
                    </button>
                  ))}
                </div>
              </div>
            ) : null}
            {detail?.messages.map(message => (
              <MessageBubble
                key={message.id}
                role={message.role}
                content={message.content}
                date={message.created_at}
                fallback={message.response_mode === 'grounded_fallback'}
              >
                {recent && matched === message.id ? <LatestDetails reply={recent.reply} /> : null}
              </MessageBubble>
            ))}
            {recent && matched === null ? (
              <>
                <MessageBubble role="user" content={recent.message} />
                <MessageBubble
                  role="assistant"
                  content={recent.reply.answer}
                  fallback={recent.reply.response_mode === 'grounded_fallback'}
                >
                  <p className="ss-chat-muted">
                    Confirmed server reply · transcript refresh pending or unavailable
                  </p>
                  <LatestDetails reply={recent.reply} />
                </MessageBubble>
              </>
            ) : null}
            {shownPending ? (
              <>
                <MessageBubble role="user" content={shownPending.message} pending />
                <div className="ss-chat-responding" role="status">
                  <span aria-hidden="true" className="ss-chat-pulse" />
                  Waiting for the assistant’s reply…
                </div>
              </>
            ) : null}
          </div>
          <div className="ss-chat-jump">
            <button
              type="button"
              className="ss-chat-secondary"
              onClick={() => {
                nearBottom.current = true;
                scrollToEnd();
              }}
            >
              ↓ Latest messages
            </button>
          </div>
          <AssistantComposer
            draft={draft}
            onChange={setDraft}
            onSend={event => void send(event)}
            pending={pending}
            disabled={composerBlocked}
            blockedReason={
              uncertain ? 'Review the previous request before sending again.' : undefined
            }
          />
        </section>
      </div>
      {drawerOpen ? (
        <AssistantHistoryDrawer onClose={closeDrawer}>
          <AssistantHistory {...historyProps} />
        </AssistantHistoryDrawer>
      ) : null}
      {deleteTarget ? (
        <ConfirmationDialog
          title="Delete conversation?"
          description={`Permanently delete “${deleteTarget.title}” and its saved messages. This cannot be undone.`}
          confirmText="Delete conversation"
          busy={deletingId !== null}
          onCancel={() => setDeleteTarget(null)}
          onConfirm={() => void deleteConversation(deleteTarget)}
        />
      ) : null}
    </CustomerAccountLayout>
  );
}
