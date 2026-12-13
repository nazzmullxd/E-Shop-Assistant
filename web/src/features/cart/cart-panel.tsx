'use client';

import Link from 'next/link';
import { useCallback, useEffect, useMemo, useRef, useState, type MouseEvent } from 'react';
import { useCustomerAuth } from '@/features/auth/auth-provider';
import { ApiError } from '@/features/auth/customer-session.ts';
import { createCatalogClient, formatPrice } from '@/features/catalog/catalog-client.ts';
import {
  cartAvailabilityLabel,
  createCartClient,
  formatCartQuantity,
  normalizeCartQuantity,
  queueCartMutation,
  quantityRule,
  validateQuantityDraft,
  type CartLine,
  type CartQuote,
} from './cart-client.ts';
import type { CatalogVariant } from '@/features/catalog/catalog-client.ts';
import { Notice } from '@/components/states';
import { useDialogFocus } from '@/components/focused-dialog';

type CartConfirmAction = { kind: 'clear' } | { kind: 'remove'; item: CartLine };

function failureMessage(error: unknown) {
  if (error instanceof ApiError || error instanceof Error) return error.message;
  return 'The cart request did not complete. Please retry.';
}
function availabilityClass(value: CartLine['availability']) {
  if (value === 'available') return 'is-available';
  if (value === 'insufficient_stock') return 'is-warning';
  return 'is-unavailable';
}
function QuantityEditor({
  item,
  value,
  disabled,
  fractional,
  rowError,
  onChange,
  onSave,
}: {
  item: CartLine;
  value: string;
  disabled: boolean;
  fractional: boolean | null;
  rowError?: string;
  onChange: (value: string) => void;
  onSave: () => void;
}) {
  const stock = Number(item.available_quantity);
  const canUpdate = item.availability !== 'inactive' && stock > 0;
  const validation = validateQuantityDraft(value, item, fractional);
  const invalid = Boolean(validation.error) && value !== item.quantity;
  const step = fractional === false ? '1' : '0.001';
  return (
    <form
      className="ss-cart-quantity"
      onSubmit={event => {
        event.preventDefault();
        if (!disabled && canUpdate && validation.changed && !validation.error) onSave();
      }}
    >
      <label htmlFor={`cart-qty-${item.variant_id}`}>
        Quantity <span>({item.unit_code})</span>
      </label>
      <div className="ss-cart-quantity-controls">
        <input
          id={`cart-qty-${item.variant_id}`}
          type="number"
          inputMode={fractional === false ? 'numeric' : 'decimal'}
          min={step}
          step={step}
          max={stock > 0 ? item.available_quantity : undefined}
          value={value}
          disabled={disabled || !canUpdate}
          onChange={event => onChange(event.target.value)}
          required
          aria-invalid={invalid || Boolean(rowError)}
          aria-describedby={`cart-stock-${item.variant_id}${invalid || rowError ? ` cart-error-${item.variant_id}` : ''}`}
        />
        <button
          type="submit"
          disabled={disabled || !canUpdate || !validation.changed || Boolean(validation.error)}
        >
          Update
        </button>
      </div>
      <span className="ss-cart-quantity-help" id={`cart-stock-${item.variant_id}`}>
        Up to {formatCartQuantity(item.available_quantity)} available.{' '}
        {fractional === false
          ? 'Whole numbers only.'
          : fractional === true
            ? 'Fractions up to three decimal places.'
            : 'Quantity rules are confirmed by the server.'}
      </span>
      {invalid || rowError ? (
        <span className="ss-cart-quantity-error" id={`cart-error-${item.variant_id}`} role="status">
          {invalid ? validation.error : rowError}
        </span>
      ) : null}
    </form>
  );
}

export function CartPanel() {
  const { session, user } = useCustomerAuth();
  const client = useMemo(() => createCartClient(session.request), [session]);
  const [rules, setRules] = useState<Record<number, CatalogVariant>>({});
  const [rowErrors, setRowErrors] = useState<Record<number, string>>({});
  const [quote, setQuote] = useState<CartQuote | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [actionError, setActionError] = useState('');
  const [notice, setNotice] = useState('');
  const [pending, setPending] = useState('');
  const [drafts, setDrafts] = useState<Record<number, string>>({});
  const [confirmAction, setConfirmAction] = useState<CartConfirmAction | null>(null);
  const active = useRef(true);
  const busy = useRef(false);
  const requestVersion = useRef(0);
  const dialogRef = useRef<HTMLElement | null>(null);
  const cancelConfirmRef = useRef<HTMLButtonElement | null>(null);
  const confirmTriggerRef = useRef<HTMLButtonElement | null>(null);

  const productScope = JSON.stringify(
    quote?.items.map(item => [item.product_id, item.product_name, item.variant_id]) ?? []
  );
  useEffect(() => {
    let current = true;
    const entries = JSON.parse(productScope) as [number, string, number][];
    if (!entries.length) {
      setRules({});
      return;
    }
    const catalog = createCatalogClient(fetch, window.location.origin);
    // One bounded public search per distinct product, at most four concurrent reads.
    const products = Array.from(new Map(entries.map(([id, name]) => [id, name])));
    const lookup = async () => {
      const found: Record<number, CatalogVariant> = {};
      for (let offset = 0; offset < products.length; offset += 4) {
        if (!current) return;
        await Promise.all(
          products.slice(offset, offset + 4).map(async ([id, name]) => {
            try {
              const page = await catalog.products({ q: name.slice(0, 100), pageSize: 100 });
              const product = page.data.find(item => item.id === id);
              for (const variant of product?.variants ?? []) found[variant.id] = variant;
            } catch {
              /* Unresolved rules remain server-authoritative. */
            }
          })
        );
      }
      if (current) setRules(found);
    };
    setRules({});
    void lookup();
    return () => {
      current = false;
    };
  }, [productScope]);
  const applyQuote = useCallback((next: CartQuote) => {
    setQuote(next);
    setDrafts(Object.fromEntries(next.items.map(line => [line.variant_id, line.quantity])));
    setLoading(false);
    setLoadError('');
  }, []);
  const reload = useCallback(async () => {
    if (busy.current) return;
    const version = ++requestVersion.current;
    setLoading(true);
    setLoadError('');
    try {
      const next = await client.getQuote();
      if (active.current && version === requestVersion.current) applyQuote(next);
    } catch (error) {
      if (active.current && version === requestVersion.current) {
        setQuote(null);
        setLoadError(failureMessage(error));
        setLoading(false);
      }
    }
  }, [client, applyQuote]);
  useEffect(() => {
    active.current = true;
    void reload();
    const refresh = () => {
      if (!document.hidden && !busy.current) void reload();
    };
    window.addEventListener('focus', refresh);
    document.addEventListener('visibilitychange', refresh);
    return () => {
      active.current = false;
      requestVersion.current += 1;
      window.removeEventListener('focus', refresh);
      document.removeEventListener('visibilitychange', refresh);
    };
  }, [reload]);
  const closeConfirmation = () => setConfirmAction(null);
  useDialogFocus(
    dialogRef,
    closeConfirmation,
    false,
    Boolean(confirmAction),
    cancelConfirmRef,
    confirmTriggerRef
  );

  const mutate = async (
    label: string,
    success: string,
    operation: () => Promise<unknown>,
    rowId?: number
  ) => {
    if (busy.current) return;
    busy.current = true;
    requestVersion.current += 1;
    setPending(label);
    setActionError('');
    setNotice('');
    if (rowId !== undefined) setRowErrors(current => ({ ...current, [rowId]: '' }));
    try {
      await queueCartMutation(() => {
        if (session.snapshot().user?.id !== user?.id) {
          throw new Error('Your session changed. Sign in again.');
        }
        return operation();
      });
      const latest = await client.getQuote();
      if (active.current) {
        applyQuote(latest);
        setNotice(success);
      }
    } catch (error) {
      if (active.current) {
        if (rowId !== undefined) {
          setRowErrors(current => ({ ...current, [rowId]: failureMessage(error) }));
        } else {
          setActionError(failureMessage(error));
        }
        setQuote(null);
        setLoading(true);
        try {
          applyQuote(await client.getQuote());
        } catch (refreshError) {
          setLoadError(failureMessage(refreshError));
          setLoading(false);
        }
      }
    } finally {
      busy.current = false;
      if (active.current) setPending('');
    }
  };
  const update = (item: CartLine) => {
    try {
      const validation = validateQuantityDraft(
        drafts[item.variant_id] ?? '',
        item,
        quantityRule(item, rules[item.variant_id])
      );
      if (validation.error) throw new Error(validation.error);
      if (!validation.changed) return;
      const quantity = normalizeCartQuantity(drafts[item.variant_id] ?? '');
      if (Number(quantity) > Number(item.available_quantity)) {
        throw new Error(
          'That quantity exceeds the currently reported stock. Reduce the quantity or remove this item.'
        );
      }
      void mutate(
        `update-${item.variant_id}`,
        'Cart quantity updated.',
        () => client.setQuantity(item.variant_id, quantity),
        item.variant_id
      );
    } catch (error) {
      setRowErrors(current => ({ ...current, [item.variant_id]: failureMessage(error) }));
      setNotice('');
    }
  };
  const remove = (item: CartLine) =>
    void mutate(`remove-${item.variant_id}`, 'Item removed from your cart.', () =>
      client.remove(item.variant_id)
    );
  const requestRemove = (item: CartLine, event: MouseEvent<HTMLButtonElement>) => {
    confirmTriggerRef.current = event.currentTarget;
    setConfirmAction({ kind: 'remove', item });
  };
  const requestClear = (event: MouseEvent<HTMLButtonElement>) => {
    confirmTriggerRef.current = event.currentTarget;
    setConfirmAction({ kind: 'clear' });
  };
  const performConfirmedAction = () => {
    if (!confirmAction) return;
    const action = confirmAction;
    closeConfirmation();
    if (action.kind === 'clear') {
      void mutate('clear', 'Your cart has been cleared.', () => client.clear());
    } else {
      remove(action.item);
    }
  };
  const blocked = Boolean(pending) || loading || Boolean(loadError);
  const pricedAt = quote ? new Date(quote.priced_at).toLocaleString('en-BD') : '—';

  return (
    <div className="container-xl storefront-page-shell ss-checkout-flow ss-cart-page">
      <header className="ss-flow-heading">
        <div>
          <span className="ss-flow-eyebrow">Your shopping bag</span>
          <h1 className="ss-flow-title">Your cart</h1>
          <p className="ss-flow-description">
            Review quantities, availability and the latest merchandise quote before checkout.
          </p>
        </div>
        <Link className="ss-flow-secondary-action" href="/products">
          <span aria-hidden="true">←</span> Continue shopping
        </Link>
      </header>
      <ol className="ss-flow-progress" aria-label="Checkout progress">
        <li className="is-current" aria-current="step">
          <span>01</span>
          <div>
            <strong>Cart</strong>
            <small>Review items</small>
          </div>
        </li>
        <li>
          <span>02</span>
          <div>
            <strong>Delivery</strong>
            <small>Choose address</small>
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
      <div className="ss-flow-messages" aria-live="polite">
        {actionError ? <Notice tone="danger">{actionError}</Notice> : null}
        {notice ? <Notice tone="success">{notice}</Notice> : null}
      </div>
      {loadError && Object.values(rowErrors).some(Boolean) ? (
        <Notice tone="danger">{Object.values(rowErrors).filter(Boolean).join(' ')}</Notice>
      ) : null}
      {loadError ? (
        <section className="ss-checkout-state-card">
          <Notice tone="danger">Could not load a current cart quote. {loadError}</Notice>
          <button
            type="button"
            className="ss-checkout-primary"
            disabled={Boolean(pending)}
            onClick={() => void reload()}
          >
            Retry quote
          </button>
        </section>
      ) : null}
      {loading && !loadError ? (
        <section className="ss-checkout-state-card" aria-busy="true">
          <p role="status" className="ss-checkout-loading-label">
            Checking your cart and current prices…
          </p>
          <div className="ss-checkout-skeleton-list">
            <span />
            <span />
            <span />
          </div>
        </section>
      ) : null}
      {!loading && quote && !quote.items.length ? (
        <div className="ss-cart-empty">
          <span className="ss-cart-empty-mark" aria-hidden="true">
            <svg viewBox="0 0 48 48" fill="none">
              <path
                d="M8 11h5l4 22h19l5-16H16"
                stroke="currentColor"
                strokeWidth="2.5"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              <circle cx="20" cy="39" r="2.5" fill="currentColor" />
              <circle cx="34" cy="39" r="2.5" fill="currentColor" />
            </svg>
          </span>
          <h2>Your cart is empty</h2>
          <p>Browse the catalog and add products when you are ready.</p>
          <Link className="ss-checkout-primary" href="/products">
            Browse products
          </Link>
        </div>
      ) : null}
      {!loading && quote && quote.items.length > 0 ? (
        <div className="ss-cart-layout">
          <section className="ss-cart-items-panel" aria-label="Cart items">
            <header className="ss-cart-panel-head">
              <div>
                <h2>
                  Items in your cart <span>{quote.items.length}</span>
                </h2>
                <p>Current prices and stock reported by SmartStock.</p>
              </div>
              <div className="ss-cart-panel-actions">
                <button
                  type="button"
                  className="ss-checkout-quiet-button"
                  disabled={blocked}
                  onClick={() => void reload()}
                >
                  {loading ? 'Refreshing…' : 'Refresh quote'}
                </button>
                <button
                  type="button"
                  className="ss-checkout-danger-link"
                  disabled={blocked}
                  onClick={requestClear}
                >
                  Clear cart
                </button>
              </div>
            </header>
            <div className="ss-cart-item-list">
              {quote.items.map(item => (
                <article className="ss-cart-item" key={item.variant_id}>
                  <span className="ss-cart-item-mark" aria-hidden="true">
                    <svg viewBox="0 0 48 48" fill="none">
                      <path
                        d="m8 15 16-8 16 8v19l-16 8-16-8V15Z"
                        stroke="currentColor"
                        strokeWidth="2"
                        strokeLinejoin="round"
                      />
                      <path
                        d="m8 15 16 8 16-8M24 23v19M16 11l16 8"
                        stroke="currentColor"
                        strokeWidth="2"
                        strokeLinejoin="round"
                      />
                    </svg>
                  </span>
                  <div className="ss-cart-item-content">
                    <div className="ss-cart-item-title-row">
                      <div>
                        <h3>{item.product_name}</h3>
                        <p>{item.variant_name}</p>
                      </div>
                      <span
                        className={`ss-cart-availability ${availabilityClass(item.availability)}`}
                      >
                        {cartAvailabilityLabel(item.availability)}
                      </span>
                    </div>
                    <div className="ss-cart-item-meta">
                      <span>
                        {formatPrice(item.unit_price, 'BDT')} <small>per {item.unit_code}</small>
                      </span>
                      <span>
                        {formatCartQuantity(item.available_quantity)} {item.unit_code} available
                      </span>
                    </div>
                    {item.availability !== 'available' ? (
                      <p className="ss-cart-item-warning" role="status">
                        This item needs attention before checkout. Review its quantity or remove it.
                      </p>
                    ) : null}
                    <div className="ss-cart-item-controls">
                      <QuantityEditor
                        item={item}
                        value={drafts[item.variant_id] ?? item.quantity}
                        disabled={blocked}
                        fractional={quantityRule(item, rules[item.variant_id])}
                        rowError={rowErrors[item.variant_id]}
                        onChange={value => {
                          setDrafts(current => ({ ...current, [item.variant_id]: value }));
                          setRowErrors(current => ({ ...current, [item.variant_id]: '' }));
                        }}
                        onSave={() => update(item)}
                      />
                      <div className="ss-cart-line-total">
                        <span>Line total</span>
                        <strong>{formatPrice(item.line_total, 'BDT')}</strong>
                      </div>
                      <button
                        type="button"
                        className="ss-cart-remove"
                        disabled={blocked}
                        onClick={event => requestRemove(item, event)}
                      >
                        {pending === `remove-${item.variant_id}` ? 'Removing…' : 'Remove item'}
                      </button>
                    </div>
                  </div>
                </article>
              ))}
            </div>
            <footer className="ss-cart-panel-foot">
              <span>
                Quantity rules depend on the product option. The server confirms all quantities and
                stock.
              </span>
              <span>Quote updated {pricedAt}</span>
            </footer>
          </section>
          <aside className="ss-cart-summary" aria-label="Order summary">
            <div className="ss-cart-summary-head">
              <div>
                <span>Live merchandise quote</span>
                <h2>Order summary</h2>
              </div>
              <span className="ss-cart-live-indicator">
                <i /> Current
              </span>
            </div>
            <div className="ss-cart-summary-rows">
              <div>
                <span>Merchandise subtotal</span>
                <strong>{formatPrice(quote.subtotal_amount, 'BDT')}</strong>
              </div>
              <div>
                <span>Delivery</span>
                <small>Calculated after address selection</small>
              </div>
            </div>
            <div className="ss-cart-summary-total">
              <span>Current subtotal</span>
              <strong>{formatPrice(quote.subtotal_amount, 'BDT')}</strong>
            </div>
            <p className="ss-cart-summary-note">
              This is a live merchandise quote, not a price lock. Delivery charges and final
              availability are confirmed during checkout.
            </p>
            {quote.can_checkout && !blocked ? (
              <Link href="/checkout" className="ss-checkout-primary ss-cart-checkout-action">
                Continue to checkout <span aria-hidden="true">→</span>
              </Link>
            ) : (
              <button
                type="button"
                className="ss-checkout-primary ss-cart-checkout-action"
                disabled
                aria-disabled="true"
              >
                Continue to checkout
              </button>
            )}
            {quote.blockers.length ? (
              <div className="ss-cart-blockers" role="status">
                <strong>Review before checkout</strong>
                <ul>
                  {quote.blockers.map((blocker, index) => (
                    <li key={`${blocker.code}-${blocker.variant_id ?? 'cart'}-${index}`}>
                      {blocker.message}
                    </li>
                  ))}
                </ul>
              </div>
            ) : (
              <div className="ss-cart-ready-note">
                <span aria-hidden="true">✓</span> Your cart meets the current merchandise checks.
              </div>
            )}
            <Link href="/products" className="ss-cart-back-link">
              Continue browsing products
            </Link>
          </aside>
        </div>
      ) : null}
      {confirmAction ? (
        <div
          className="ss-checkout-dialog-backdrop"
          role="presentation"
          onClick={event => {
            if (event.target === event.currentTarget) closeConfirmation();
          }}
        >
          <section
            ref={dialogRef}
            className="ss-checkout-confirm-dialog"
            role="alertdialog"
            tabIndex={-1}
            aria-modal="true"
            aria-labelledby="ss-cart-confirm-title"
            aria-describedby="ss-cart-confirm-copy"
          >
            <span className="ss-checkout-dialog-mark" aria-hidden="true">
              !
            </span>
            <h2 id="ss-cart-confirm-title">
              {confirmAction.kind === 'clear' ? 'Clear your cart?' : 'Remove this item?'}
            </h2>
            <p id="ss-cart-confirm-copy">
              {confirmAction.kind === 'clear'
                ? 'All items will be removed from your cart. This action cannot be undone.'
                : `${confirmAction.item.product_name} (${confirmAction.item.variant_name}) will be removed from your cart.`}
            </p>
            <div className="ss-checkout-dialog-actions">
              <button
                type="button"
                className="ss-checkout-quiet-button"
                ref={cancelConfirmRef}
                onClick={closeConfirmation}
              >
                Keep items
              </button>
              <button
                type="button"
                className="ss-checkout-danger-button"
                onClick={performConfirmedAction}
              >
                {' '}
                {confirmAction.kind === 'clear' ? 'Clear cart' : 'Remove item'}
              </button>
            </div>
          </section>
        </div>
      ) : null}
    </div>
  );
}
