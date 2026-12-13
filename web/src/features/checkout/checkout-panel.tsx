'use client';

import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { useCustomerAuth } from '@/features/auth/auth-provider';
import { CART_CHANGED_EVENT, formatCartQuantity } from '@/features/cart/cart-client.ts';
import { formatPrice } from '@/features/catalog/catalog-client.ts';
import {
  createCheckoutClient,
  quoteSignature,
  type Address,
  type Receipt,
  type RecentOrder,
  newAttempt,
  readPendingAttempt,
  writePendingAttempt,
  clearCompletedAttempt,
  type CheckoutAttempt,
  type AttemptStore,
  type CorruptCheckoutAttempt,
  quotePresentation,
  beginQuote,
  finishQuote,
  quoteAlignedFor,
  checkoutQuoteMatches,
  emptyQuote,
  type QuoteState,
} from './checkout-client.ts';
import { CheckoutAddressEditor } from './checkout-address-editor';
import { Notice } from '@/components/states';

function message(e: unknown) {
  return e instanceof Error ? e.message : 'Unable to complete the request.';
}
function storage(): AttemptStore | null {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}
function when(timestamp: string) {
  return Number.isFinite(Date.parse(timestamp))
    ? new Date(timestamp).toLocaleString('en-BD')
    : 'Unknown time';
}

function CheckoutReceipt({ receipt }: { receipt: Receipt }) {
  return (
    <>
      <ol className="ss-flow-progress ss-flow-progress-complete" aria-label="Checkout progress">
        <li className="is-complete">
          <span aria-hidden="true">✓</span>
          <div>
            <strong>Cart</strong>
            <small>Reviewed</small>
          </div>
        </li>
        <li className="is-complete">
          <span aria-hidden="true">✓</span>
          <div>
            <strong>Delivery</strong>
            <small>Confirmed</small>
          </div>
        </li>
        <li className="is-current" aria-current="step">
          <span aria-hidden="true">✓</span>
          <div>
            <strong>Order placed</strong>
            <small>Receipt saved</small>
          </div>
        </li>
      </ol>
      <section className="ss-receipt-card" aria-labelledby="ss-receipt-title">
        <header className="ss-receipt-head">
          <span className="ss-receipt-success-mark" aria-hidden="true">
            ✓
          </span>
          <div>
            <span className="ss-flow-eyebrow">
              {receipt.replayed ? 'Existing order retrieved' : 'Order confirmed'}
            </span>
            <h2 id="ss-receipt-title">Thank you. Your order is placed.</h2>
            <p>Keep this order number for your records.</p>
          </div>
        </header>
        <div className="ss-receipt-order-meta">
          <div>
            <span>Order number</span>
            <strong>{receipt.order_number}</strong>
          </div>
          <div>
            <span>Placed</span>
            <strong>{when(receipt.created_at)}</strong>
          </div>
          <div>
            <span>Payment method</span>
            <strong>Cash on Delivery</strong>
          </div>
          <div>
            <span>Order status</span>
            <strong className="ss-receipt-status">{receipt.status}</strong>
          </div>
          <div>
            <span>Payment status</span>
            <strong>{receipt.payment_status}</strong>
          </div>
        </div>
        <div className="ss-receipt-content">
          <div className="ss-receipt-items">
            <h3>Order items</h3>
            {receipt.items.map((line, index) => (
              <div className="ss-receipt-item" key={`${line.sku || line.product_name}-${index}`}>
                <div>
                  <strong>{line.product_name}</strong>
                  <span>
                    {line.variant_name ? `${line.variant_name} · ` : ''}
                    {formatCartQuantity(line.quantity)} {line.unit_code}
                  </span>
                </div>
                <strong>{formatPrice(line.line_total, 'BDT')}</strong>
              </div>
            ))}
          </div>
          <aside className="ss-receipt-totals">
            <h3>Saved order total</h3>
            <div>
              <span>Merchandise</span>
              <strong>{formatPrice(receipt.subtotal_amount, 'BDT')}</strong>
            </div>
            <div>
              <span>Delivery fee</span>
              <strong>{formatPrice(receipt.delivery_fee, 'BDT')}</strong>
            </div>
            <div className="is-total">
              <span>Total due on delivery</span>
              <strong>{formatPrice(receipt.total_amount, 'BDT')}</strong>
            </div>
            <p>
              These amounts are the persisted checkout snapshot. Later delivery-zone price changes
              do not change this order.
            </p>
          </aside>
        </div>
        <div className="ss-receipt-actions">
          <Link className="ss-checkout-primary" href={`/orders/${receipt.order_id}`}>
            View order and tracking <span aria-hidden="true">→</span>
          </Link>
          <Link className="ss-checkout-secondary" href="/products">
            Continue shopping
          </Link>
        </div>
      </section>
    </>
  );
}

export function CheckoutPanel() {
  const { session, user } = useCustomerAuth();
  const router = useRouter();
  const params = useSearchParams();
  const requestedAddress = Number(params.get('address_id'));
  const client = useMemo(() => createCheckoutClient(session.request), [session]);
  const [addresses, setAddresses] = useState<Address[]>([]);
  const [addressesLoaded, setAddressesLoaded] = useState(false);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [quote, setQuote] = useState<QuoteState>(emptyQuote);
  const { cart, delivery, busy: quoteBusy, error: quoteError } = quote;
  const [loading, setLoading] = useState(true);
  const [actionError, setError] = useState('');
  const [notice, setNotice] = useState('');
  const error = actionError || quoteError;
  const [addressEditor, setAddressEditor] = useState<{ address: Address | null } | null>(null);
  const [note, setNote] = useState('');
  const [recovery, setRecovery] = useState<
    CheckoutAttempt | CorruptCheckoutAttempt | null | undefined
  >(undefined);
  const attemptStateLoaded = recovery !== undefined;
  const attemptCorrupt = Boolean(recovery && 'corrupt' in recovery);
  const attempt = recovery && !('corrupt' in recovery) ? recovery : null;
  const [storageAvailable, setStorageAvailable] = useState(true);
  const [pending, setPending] = useState(false);
  const [receipt, setReceipt] = useState<Receipt | null>(null);
  const [recent, setRecent] = useState<RecentOrder[] | null>(null);
  const [recentError, setRecentError] = useState('');
  const busy = useRef(false);
  const active = useRef(false);
  const quoteVersion = useRef(0);

  const ownerId = user?.id;
  const ownsResponse = useCallback(
    () => active.current && ownerId !== undefined && session.snapshot().user?.id === ownerId,
    [session, ownerId]
  );
  const loadQuotes = useCallback(
    async (addressId: number | null, force = false) => {
      const version = ++quoteVersion.current;
      setQuote(previous => beginQuote(previous, addressId, force));
      try {
        const [latestCart, latestDelivery] = await Promise.all([
          client.cartQuote(),
          addressId ? client.deliveryQuote(addressId) : Promise.resolve(null),
        ]);
        if (ownsResponse() && version === quoteVersion.current) {
          setQuote(finishQuote(addressId, latestCart, latestDelivery));
        }
      } catch (e) {
        if (ownsResponse() && version === quoteVersion.current) {
          setQuote(previous => ({ ...previous, busy: false, error: message(e) }));
        }
      }
    },
    [client, ownsResponse]
  );

  useEffect(() => {
    active.current = true;
    let cancelled = false;
    const current = () => !cancelled && ownsResponse();
    const load = async () => {
      setLoading(true);
      setError('');
      try {
        const saved = await client.listAddresses();
        if (!current()) return;
        setAddresses(saved);
        setAddressesLoaded(true);
        const chosen =
          Number.isSafeInteger(requestedAddress) &&
          requestedAddress > 0 &&
          saved.some(a => a.id === requestedAddress)
            ? requestedAddress
            : ((saved.find(a => a.is_default) || saved[0])?.id ?? null);
        setSelectedId(chosen);
        await loadQuotes(chosen);
      } catch (e) {
        if (current()) setError(message(e));
      } finally {
        if (current()) setLoading(false);
      }
    };
    void load();
    return () => {
      cancelled = true;
      active.current = false;
      quoteVersion.current += 1;
    };
    // The initial selected query ID is read once; later changes go through selectAddress.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [client, loadQuotes, ownsResponse]);

  useEffect(() => {
    if (ownerId === undefined) return;
    const store = storage();
    setStorageAvailable(Boolean(store));
    try {
      const saved = readPendingAttempt(store, ownerId);
      setRecovery(saved);
      if (saved && 'corrupt' in saved) {
        setError(
          'A previous checkout attempt could not be read. Review your recent orders before contacting support; a new order is blocked in this tab.'
        );
      } else if (saved) {
        setNote(saved.note);
      }
    } catch {
      setStorageAvailable(false);
      setRecovery(null);
    }
  }, [ownerId]);

  useEffect(() => {
    const refresh = () => {
      if (
        !document.hidden &&
        !busy.current &&
        attemptStateLoaded &&
        !attempt &&
        !attemptCorrupt &&
        !receipt &&
        selectedId !== null
      ) {
        void loadQuotes(selectedId);
      }
    };
    window.addEventListener('focus', refresh);
    document.addEventListener('visibilitychange', refresh);
    return () => {
      window.removeEventListener('focus', refresh);
      document.removeEventListener('visibilitychange', refresh);
    };
  }, [attemptStateLoaded, attempt, attemptCorrupt, receipt, selectedId, loadQuotes]);

  const selectAddress = (id: number) => {
    if (busy.current || attempt || attemptCorrupt) return;
    if (!addresses.some(address => address.id === id)) return;
    setSelectedId(id);
    setRecent(null);
    setNotice('');
    setError('');
    router.replace(`/checkout?address_id=${id}`, { scroll: false });
    void loadQuotes(id);
  };
  const addressSaved = (saved: Address) => {
    if (!ownsResponse()) return;
    setAddresses(previous => [
      ...previous
        .filter(item => item.id !== saved.id)
        .map(item => (saved.is_default ? { ...item, is_default: false } : item)),
      saved,
    ]);
    setSelectedId(saved.id);
    setAddressEditor(null);
    setNotice('Delivery address saved. Review the updated quote before ordering.');
    setError('');
    router.replace(`/checkout?address_id=${saved.id}`, { scroll: false });
    void loadQuotes(saved.id, true);
  };
  const selected = addresses.find(address => address.id === selectedId) || null;
  const quoteAligned = quoteAlignedFor(cart, delivery, selectedId);
  const quoteStatus = quotePresentation({
    busy: quoteBusy,
    error: quoteError,
    cart,
    delivery,
    selectedId,
  });
  const ready = Boolean(
    attemptStateLoaded &&
      selected &&
      quoteAligned &&
      cart?.can_checkout &&
      delivery?.can_checkout &&
      !quoteBusy &&
      !loading &&
      !error &&
      !attempt &&
      !attemptCorrupt &&
      !pending &&
      !addressEditor &&
      storageAvailable
  );
  const blockers = [...(cart?.blockers || []), ...(delivery?.blockers || [])].map(
    item => item.message
  );
  const refresh = () => {
    if (!busy.current && !attempt && !attemptCorrupt) {
      setError('');
      void loadQuotes(selectedId);
    }
  };
  const runAction = async (work: () => Promise<void>, onError: (error: unknown) => void) => {
    if (busy.current || !ownsResponse()) return;
    busy.current = true;
    setPending(true);
    try {
      await work();
    } catch (e) {
      if (ownsResponse()) onError(e);
    } finally {
      busy.current = false;
      if (ownsResponse()) setPending(false);
    }
  };
  const completeOrder = (
    result: Receipt,
    submitted: CheckoutAttempt,
    store: AttemptStore | null,
    success: string
  ) => {
    // Only clear the exact completed attempt, even if this view is no longer mounted.
    try {
      clearCompletedAttempt(store, submitted);
    } catch {}
    if (session.snapshot().user?.id === submitted.userId) {
      window.dispatchEvent(new Event(CART_CHANGED_EVENT));
    }
    if (!ownsResponse()) return;
    setReceipt(result);
    setRecovery(null);
    setNotice(success);
  };
  const place = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy.current || !ready || !user || !selectedId || !cart || !delivery || !ownsResponse()) {
      return;
    }
    const store = storage();
    if (!store) {
      setStorageAvailable(false);
      setError(
        'Session storage is unavailable; safe checkout retry across reload cannot be guaranteed.'
      );
      return;
    }
    let existing;
    try {
      existing = readPendingAttempt(store, user.id);
    } catch {
      setStorageAvailable(false);
      setError('Checkout state storage cannot be read; no request was submitted.');
      return;
    }
    if (existing) {
      setRecovery(existing);
      setError('An earlier checkout attempt needs reconciliation. A new order was not submitted.');
      return;
    }
    setError('');
    setNotice('');
    await runAction(
      async () => {
        // Invalidate any background quote refresh before starting the submission preflight.
        quoteVersion.current += 1;
        const [latestCart, latestDelivery] = await Promise.all([
          client.cartQuote(),
          client.deliveryQuote(selectedId),
        ]).catch(e => {
          if (ownsResponse()) {
            setQuote(previous => ({ ...previous, busy: false, error: message(e) }));
          }
          throw e;
        });
        if (!ownsResponse()) return;
        setQuote(finishQuote(selectedId, latestCart, latestDelivery));
        if (!checkoutQuoteMatches(cart, delivery, latestCart, latestDelivery, selectedId)) {
          throw new Error(
            'Your cart or delivery quote changed. Review the new amounts, refresh the quote, then press Place order again.'
          );
        }
        // Persist before POST; recheck after the asynchronous preflight.
        const outstanding = readPendingAttempt(store, user.id);
        if (outstanding) {
          setRecovery(outstanding);
          throw new Error(
            'An earlier checkout attempt needs reconciliation. A new order was not submitted.'
          );
        }
        const next = newAttempt(
          user.id,
          selectedId,
          note,
          quoteSignature(latestCart, latestDelivery)!
        );
        writePendingAttempt(store, next);
        setRecovery(next);
        const result = await client.checkout(next.addressId, next.note, next.key);
        completeOrder(
          result,
          next,
          store,
          result.replayed
            ? 'Existing order retrieved safely.'
            : 'Order placed. Your final amount is shown in the receipt.'
        );
      },
      e => setError(message(e))
    );
  };
  const retry = async () => {
    if (
      busy.current ||
      !attempt ||
      !user ||
      attempt.userId !== user.id ||
      attemptCorrupt ||
      !ownsResponse()
    ) {
      return;
    }
    setError('');
    setNotice('');
    await runAction(
      async () => {
        // Same key, address and note; do not re-preflight a converted cart.
        const result = await client.checkout(attempt.addressId, attempt.note, attempt.key);
        completeOrder(
          result,
          attempt,
          storage(),
          result.replayed ? 'Previously completed order retrieved.' : 'Order confirmed.'
        );
      },
      e =>
        setError(
          `${message(e)} The result may still be uncertain. Review recent orders before taking another action.`
        )
    );
  };
  const reviewOrders = () => {
    if (busy.current) return;
    setRecentError('');
    return runAction(
      async () => {
        const orders = await client.recentOrders();
        if (ownsResponse()) setRecent(orders);
      },
      e => setRecentError(message(e))
    );
  };

  return (
    <div className="container-xl storefront-page-shell ss-checkout-flow ss-checkout-page">
      <header className="ss-flow-heading">
        <div>
          <span className="ss-flow-eyebrow">Step 2 · Delivery and payment</span>
          <h1 className="ss-flow-title">Checkout</h1>
          <p className="ss-flow-description">
            Choose where your order should arrive, review the live delivery quote and confirm Cash
            on Delivery.
          </p>
        </div>
        <Link className="ss-flow-secondary-action" href="/cart">
          <span aria-hidden="true">←</span> Back to cart
        </Link>
      </header>
      {!receipt ? (
        <ol className="ss-flow-progress" aria-label="Checkout progress">
          <li className="is-complete">
            <span aria-hidden="true">✓</span>
            <div>
              <strong>Cart</strong>
              <small>Items reviewed</small>
            </div>
          </li>
          <li className="is-current" aria-current="step">
            <span>02</span>
            <div>
              <strong>Delivery</strong>
              <small>Address and quote</small>
            </div>
          </li>
          <li>
            <span>03</span>
            <div>
              <strong>Confirmation</strong>
              <small>Place COD order</small>
            </div>
          </li>
        </ol>
      ) : null}
      <div className="ss-flow-messages" aria-live="polite">
        {notice ? <Notice tone="success">{notice}</Notice> : null}
        {error ? <Notice tone="danger">{error}</Notice> : null}
        {!storageAvailable && !receipt ? (
          <Notice tone="warning">
            Secure tab storage is unavailable. Order submission is disabled because a safe retry key
            cannot be preserved across reload.
          </Notice>
        ) : null}
      </div>

      {loading || !attemptStateLoaded ? (
        <section className="ss-checkout-state-card" aria-busy="true">
          <p role="status" className="ss-checkout-loading-label">
            Loading saved addresses and current checkout information…
          </p>
          <div className="ss-checkout-skeleton-list">
            <span />
            <span />
            <span />
          </div>
        </section>
      ) : null}

      {receipt ? <CheckoutReceipt receipt={receipt} /> : null}

      {!receipt && (attempt || attemptCorrupt) ? (
        <section className="ss-checkout-uncertain" aria-labelledby="ss-checkout-uncertain-title">
          <div className="ss-checkout-uncertain-mark" aria-hidden="true">
            !
          </div>
          <div className="ss-checkout-uncertain-body">
            <span className="ss-flow-eyebrow">Action required</span>
            <h2 id="ss-checkout-uncertain-title">Checkout confirmation needs attention</h2>
            <p>
              A previous checkout request may already have created an order. Do not start another
              checkout. No new idempotency key will be generated. Review recent orders or retry the
              original request with its existing key.
            </p>
            {attempt ? (
              <dl className="ss-checkout-attempt-meta">
                <div>
                  <dt>Attempt started</dt>
                  <dd>{when(new Date(attempt.startedAt).toISOString())}</dd>
                </div>
                <div>
                  <dt>Saved delivery address</dt>
                  <dd>Address #{attempt.addressId}</dd>
                </div>
                <div>
                  <dt>Retry protection</dt>
                  <dd>Original request key retained</dd>
                </div>
              </dl>
            ) : (
              <p className="ss-checkout-attempt-corrupt">
                The saved attempt details could not be read. A new order is blocked in this tab.
                Review recent orders and contact support if the result remains unclear.
              </p>
            )}
            <div className="ss-checkout-uncertain-actions">
              <button
                type="button"
                className="ss-checkout-secondary"
                disabled={pending}
                onClick={() => void reviewOrders()}
              >
                {pending ? 'Loading recent orders…' : 'Review recent orders'}
              </button>
              {attempt ? (
                <button
                  type="button"
                  className="ss-checkout-primary"
                  disabled={pending}
                  onClick={() => void retry()}
                >
                  {pending ? 'Checking original request…' : 'Retry original request safely'}
                </button>
              ) : null}
            </div>
            {recentError ? <Notice tone="danger">{recentError}</Notice> : null}
            {recent ? (
              <section className="ss-checkout-recent" aria-labelledby="ss-checkout-recent-title">
                <h3 id="ss-checkout-recent-title">Your 20 most recent orders</h3>
                {recent.length === 0 ? (
                  <p>
                    No recent orders were returned. This alone does not prove the earlier checkout
                    failed.
                  </p>
                ) : (
                  <div className="ss-checkout-recent-list">
                    {recent.map(order => (
                      <Link
                        className="ss-checkout-recent-item"
                        key={order.id}
                        href={`/orders/${order.id}`}
                      >
                        <span>
                          <strong>{order.order_number}</strong>
                          <small>
                            {when(order.created_at)} ·{' '}
                            {order.items
                              .map(
                                item =>
                                  `${item.product_name} × ${formatCartQuantity(item.quantity)}`
                              )
                              .join(', ')}
                          </small>
                        </span>
                        <span>
                          <strong>{formatPrice(order.total_amount, 'BDT')}</strong>
                          <small>{order.status}</small>
                        </span>
                        <b aria-hidden="true">→</b>
                      </Link>
                    ))}
                  </div>
                )}
                <p className="ss-checkout-recent-note">
                  This list helps reconciliation but does not itself prove whether the outstanding
                  request committed. Open an order for details and tracking; a recent-order match
                  alone does not establish whether this request committed.
                </p>
              </section>
            ) : null}
          </div>
        </section>
      ) : null}

      {!receipt && attemptStateLoaded && !loading && !attempt && !attemptCorrupt ? (
        <form className="ss-checkout-grid" onSubmit={event => void place(event)}>
          <div className="ss-checkout-main">
            {!addressesLoaded ? (
              <section className="ss-checkout-card ss-checkout-no-address">
                <span className="ss-checkout-card-index">01</span>
                <div>
                  <h2>Saved addresses could not be loaded</h2>
                  <p>
                    SmartStock could not retrieve your delivery addresses. No order can be submitted
                    until the address list is available.
                  </p>
                  <button
                    type="button"
                    className="ss-checkout-secondary"
                    onClick={() => window.location.reload()}
                  >
                    Retry address loading
                  </button>
                </div>
              </section>
            ) : null}
            {addressesLoaded && addresses.length === 0 ? (
              <section className="ss-checkout-card ss-checkout-no-address">
                <span className="ss-checkout-card-index">01</span>
                <div>
                  <h2>No saved delivery address</h2>
                  <p>
                    Add a delivery address before requesting a delivery quote. Your checkout will
                    stay open while you save it.
                  </p>
                  <button
                    type="button"
                    className="ss-checkout-primary"
                    onClick={() => setAddressEditor({ address: null })}
                  >
                    Add a delivery address
                  </button>
                </div>
              </section>
            ) : null}
            {addresses.length > 0 ? (
              <section className="ss-checkout-card" aria-labelledby="ss-checkout-address-title">
                <header className="ss-checkout-card-head">
                  <span className="ss-checkout-card-index">01</span>
                  <div>
                    <h2 id="ss-checkout-address-title">Delivery address</h2>
                    <p>Choose one of your saved addresses for this order.</p>
                  </div>
                  <button
                    type="button"
                    className="ss-checkout-secondary"
                    disabled={pending}
                    onClick={() => setAddressEditor({ address: null })}
                  >
                    Add address
                  </button>
                </header>
                <fieldset className="ss-address-choice-list">
                  <legend className="ss-visually-hidden">Choose a saved delivery address</legend>
                  {addresses.map(address => (
                    <label
                      className={`ss-address-choice ${selectedId === address.id ? 'is-selected' : ''}`}
                      key={address.id}
                      htmlFor={`checkout-address-${address.id}`}
                    >
                      <input
                        id={`checkout-address-${address.id}`}
                        type="radio"
                        name="checkout-address"
                        value={address.id}
                        checked={selectedId === address.id}
                        disabled={pending || Boolean(attempt) || attemptCorrupt}
                        onChange={() => selectAddress(address.id)}
                      />
                      <span className="ss-address-choice-radio" aria-hidden="true" />
                      <span className="ss-address-choice-copy">
                        <span className="ss-address-choice-title">
                          {address.label || 'Delivery address'}
                          {address.is_default ? <em>Default</em> : null}
                        </span>
                        <strong>{address.recipient_name}</strong>
                        <small>{address.phone}</small>
                        <span>
                          {[
                            address.address_line1,
                            address.address_line2,
                            address.area,
                            address.city,
                            address.postal_code,
                          ]
                            .filter(Boolean)
                            .join(', ')}
                        </span>
                        {address.delivery_instructions ? (
                          <small>Delivery note: {address.delivery_instructions}</small>
                        ) : null}
                      </span>
                      <span className="ss-address-choice-state">
                        {selectedId === address.id ? 'Selected' : 'Choose'}
                      </span>
                    </label>
                  ))}
                </fieldset>
                <div className="ss-ui14-address-actions">
                  {selected ? (
                    <button
                      type="button"
                      className="ss-checkout-secondary"
                      disabled={pending}
                      onClick={() => setAddressEditor({ address: selected })}
                    >
                      Edit selected address
                    </button>
                  ) : null}
                  <Link className="ss-checkout-inline-link" href="/addresses">
                    Manage addresses
                  </Link>
                </div>
              </section>
            ) : null}

            {addressesLoaded && addresses.length > 0 ? (
              <>
                <section className="ss-checkout-card" aria-labelledby="ss-checkout-service-title">
                  <header className="ss-checkout-card-head">
                    <span className="ss-checkout-card-index">02</span>
                    <div>
                      <h2 id="ss-checkout-service-title">Delivery availability</h2>
                      <p>Coverage and fees are checked for the selected address.</p>
                    </div>
                    <button
                      type="button"
                      className="ss-checkout-text-button"
                      disabled={pending || quoteBusy || loading || !selectedId}
                      onClick={refresh}
                    >
                      Refresh quote
                    </button>
                  </header>
                  {quoteBusy ? (
                    <p className="ss-checkout-inline-status" role="status">
                      Refreshing merchandise and delivery prices…
                    </p>
                  ) : null}
                  {selected && delivery?.serviceable ? (
                    <div className="ss-checkout-serviceable">
                      <span aria-hidden="true">✓</span>
                      <div>
                        <strong>Delivery is available</strong>
                        <p>
                          {delivery.delivery_zone?.name ||
                            'A delivery zone is assigned to this address.'}
                        </p>
                      </div>
                    </div>
                  ) : null}
                  {selected && delivery && !delivery.serviceable ? (
                    <Notice tone="warning">
                      {delivery.reason || 'Delivery is unavailable at this address.'}
                    </Notice>
                  ) : null}
                  {cart && delivery && !quoteAligned ? (
                    <Notice tone="warning">
                      Cart and delivery quote amounts are out of sync. Refresh the quote before
                      checkout.
                    </Notice>
                  ) : null}
                  {blockers.length ? (
                    <div className="ss-checkout-blockers">
                      <strong>Checkout unavailable</strong>
                      <ul>
                        {blockers.map((blocker, index) => (
                          <li key={`${index}-${blocker}`}>{blocker}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                  {!selected ? (
                    <p className="ss-checkout-muted">
                      Select a saved address to check delivery coverage and price.
                    </p>
                  ) : null}
                </section>

                <section className="ss-checkout-card" aria-labelledby="ss-checkout-note-title">
                  <header className="ss-checkout-card-head">
                    <span className="ss-checkout-card-index">03</span>
                    <div>
                      <h2 id="ss-checkout-note-title">Delivery instructions</h2>
                      <p>Optional information for the delivery team.</p>
                    </div>
                  </header>
                  <label className="ss-checkout-field-label" htmlFor="checkout-note">
                    Note for delivery <span>Optional</span>
                  </label>
                  <textarea
                    id="checkout-note"
                    className="ss-checkout-textarea"
                    rows={4}
                    maxLength={1000}
                    value={note}
                    disabled={pending || Boolean(attempt) || attemptCorrupt}
                    onChange={event => setNote(event.target.value)}
                    placeholder="Add a helpful delivery instruction (up to 1,000 characters)."
                  />
                  <div className="ss-checkout-field-footer">
                    <span>Do not include payment details or sensitive information.</span>
                    <span>{note.length}/1,000</span>
                  </div>
                </section>

                <section
                  className="ss-checkout-cod-card"
                  aria-label="Cash on Delivery payment method"
                >
                  <span className="ss-checkout-cod-mark" aria-hidden="true">
                    <svg viewBox="0 0 32 32" fill="none">
                      <rect
                        x="3"
                        y="7"
                        width="26"
                        height="18"
                        rx="3"
                        stroke="currentColor"
                        strokeWidth="1.8"
                      />
                      <path
                        d="M3 13h26M10 20h5"
                        stroke="currentColor"
                        strokeWidth="1.8"
                        strokeLinecap="round"
                      />
                      <circle cx="22" cy="19" r="3" stroke="currentColor" strokeWidth="1.6" />
                    </svg>
                  </span>
                  <div>
                    <strong>Cash on Delivery</strong>
                    <p>
                      Pay the order total in cash when your order arrives. No online payment is
                      collected during checkout.
                    </p>
                  </div>
                  <span className="ss-checkout-cod-selected">Selected</span>
                </section>
              </>
            ) : null}
          </div>

          <aside className="ss-checkout-summary" aria-label="Final order summary">
            <header className="ss-checkout-summary-head">
              <div>
                <span>Live server quote</span>
                <h2>Order summary</h2>
              </div>
              <span
                role="status"
                className={`ss-cart-live-indicator ${quoteStatus === 'Current' ? '' : 'is-not-current'}`}
              >
                <i aria-hidden="true" /> {quoteStatus}
              </span>
            </header>
            {quoteStatus === 'Updating' || quoteStatus === 'Stale' ? (
              <p role="status" className="ss-checkout-muted">
                Showing the previous quote. These amounts are not ready for order submission.
              </p>
            ) : null}
            {cart?.items.length ? (
              <div className="ss-checkout-summary-items">
                {cart.items.map(item => (
                  <div className="ss-checkout-summary-item" key={item.variant_id}>
                    <span>
                      <strong>{item.product_name}</strong>
                      <small>
                        {item.variant_name} · {formatCartQuantity(item.quantity)} {item.unit_code}
                      </small>
                    </span>
                    <strong>{formatPrice(item.line_total, 'BDT')}</strong>
                  </div>
                ))}
              </div>
            ) : (
              <p className="ss-checkout-muted">
                {quoteBusy ? 'Refreshing cart items…' : 'Cart quote unavailable.'}
              </p>
            )}
            <div className="ss-checkout-summary-rows">
              {cart ? (
                <div>
                  <span>Merchandise subtotal</span>
                  <strong>{formatPrice(cart.subtotal_amount, 'BDT')}</strong>
                </div>
              ) : null}
              <div>
                <span>Delivery fee</span>
                <strong>
                  {delivery?.delivery_fee !== null && delivery?.delivery_fee !== undefined
                    ? formatPrice(delivery.delivery_fee, 'BDT')
                    : '—'}
                </strong>
              </div>
              <div className="is-total">
                <span>Estimated total</span>
                <strong>
                  {delivery?.total_amount !== null && delivery?.total_amount !== undefined
                    ? formatPrice(delivery.total_amount, 'BDT')
                    : '—'}
                </strong>
              </div>
            </div>
            {delivery?.delivery_zone ? (
              <p className="ss-checkout-summary-detail">
                Delivery zone: <strong>{delivery.delivery_zone.name}</strong>
              </p>
            ) : null}
            {delivery?.minimum_order_amount !== null &&
            delivery?.minimum_order_amount !== undefined ? (
              <p className="ss-checkout-summary-detail">
                Minimum order: <strong>{formatPrice(delivery.minimum_order_amount, 'BDT')}</strong>
              </p>
            ) : null}
            {delivery?.free_delivery_applied ? (
              <p className="ss-checkout-free-delivery">✓ Free-delivery threshold applied.</p>
            ) : null}
            {delivery?.priced_at ? (
              <p className="ss-checkout-quote-time">Quote updated {when(delivery.priced_at)}</p>
            ) : null}
            <button
              type="submit"
              className="ss-checkout-primary ss-checkout-place-order"
              disabled={!ready}
              aria-describedby={!ready ? 'checkout-submit-blocker' : undefined}
            >
              {pending ? 'Placing order…' : 'Place Cash on Delivery order'}{' '}
              <span aria-hidden="true">→</span>
            </button>
            {!ready ? (
              <p id="checkout-submit-blocker" className="ss-checkout-muted">
                {pending
                  ? 'Confirming your order…'
                  : !storageAvailable
                    ? 'Secure tab storage is required.'
                    : !selected
                      ? 'Choose a saved address.'
                      : quoteBusy
                        ? 'Wait for the latest quote.'
                        : error
                          ? 'Refresh the quote before ordering.'
                          : !quoteAligned
                            ? 'A matching cart and delivery quote is required.'
                            : blockers[0] || 'Checkout is not currently available.'}
              </p>
            ) : null}
            <button
              type="button"
              className="ss-checkout-secondary ss-checkout-refresh-button"
              disabled={pending || quoteBusy || loading || !selectedId}
              onClick={refresh}
            >
              Refresh live quote
            </button>
            <p className="ss-checkout-summary-disclaimer">
              The quote is not a price lock. FastAPI checks stock, coverage and prices again when
              the order is submitted. The final saved receipt is authoritative.
            </p>
          </aside>
        </form>
      ) : null}
      {addressEditor ? (
        <CheckoutAddressEditor
          address={addressEditor.address}
          client={client}
          onClose={() => setAddressEditor(null)}
          onSaved={addressSaved}
        />
      ) : null}
    </div>
  );
}
