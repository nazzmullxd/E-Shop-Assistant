'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { useCustomerAuth } from '@/features/auth/auth-provider';
import { savePurchaseIntent } from '@/features/auth/purchase-intent.ts';
import { customerLoginHref } from '@/features/auth/safe-return.ts';
import { nextCartQuantity, validPurchaseQuantity } from '@/features/catalog/catalog-client.ts';
import type { CatalogVariant } from '@/features/catalog/catalog-client.ts';
import { createCartClient, queueCartMutation } from './cart-client.ts';

/** Adds the selected variant through the same-origin cart API. */
export function AddToCart({
  variant,
  returnTo,
  quantity = 1,
  productName,
  valid = true,
}: {
  variant: CatalogVariant;
  returnTo: string;
  quantity?: number;
  productName?: string;
  valid?: boolean;
}) {
  const { status, session, user } = useCustomerAuth();
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const [feedback, setFeedback] = useState<{ tone: 'success' | 'danger'; text: string } | null>(
    null
  );
  const canAdd = valid && validPurchaseQuantity(variant, quantity);
  const add = async () => {
    if (pending || !canAdd) return;
    setFeedback(null);
    if (status === 'checking') {
      setFeedback({ tone: 'danger', text: 'Checking your customer session. Please retry.' });
      return;
    }
    if (status === 'unavailable') {
      setFeedback({
        tone: 'danger',
        text: 'Sign-in service is unavailable. Retry when it is online.',
      });
      return;
    }
    if (status !== 'authenticated') {
      try {
        savePurchaseIntent(window.sessionStorage, returnTo, variant.id, quantity);
      } catch {
        /* Browsing remains possible without tab storage. */
      }
      router.push(customerLoginHref(returnTo));
      return;
    }
    setPending(true);
    try {
      await queueCartMutation(async () => {
        if (session.snapshot().user?.id !== user?.id) {
          throw new Error('Your session changed. Sign in again.');
        }
        const cartClient = createCartClient(session.request);
        const cart = await cartClient.getCart();
        const existing = cart.items.find(item => item.variant_id === variant.id)?.quantity ?? '0';
        const next = nextCartQuantity(existing, String(quantity), variant);
        if (session.snapshot().user?.id !== user?.id) {
          throw new Error('Your session changed. Sign in again.');
        }
        await cartClient.setQuantity(variant.id, next);
      });
      setFeedback({
        tone: 'success',
        text: `Added ${quantity} ${variant.unit_code} of ${productName ? `${productName} (${variant.variant_name})` : variant.variant_name} to your cart.`,
      });
    } catch (e) {
      setFeedback({
        tone: 'danger',
        text: e instanceof Error ? e.message : 'Could not add the item. Please retry.',
      });
    } finally {
      setPending(false);
    }
  };
  return (
    <div className="storefront-purchase-action">
      <button
        type="button"
        className="btn btn-smartstock"
        onClick={() => void add()}
        disabled={!canAdd || pending}
      >
        {pending
          ? 'Adding…'
          : canAdd
            ? 'Add to Cart'
            : !valid
              ? 'Enter a valid quantity'
              : 'Unavailable'}
      </button>
      {feedback ? (
        <span
          className={`storefront-action-feedback text-${feedback.tone}`}
          role={feedback.tone === 'success' ? 'status' : 'alert'}
        >
          {feedback.text}
        </span>
      ) : null}
    </div>
  );
}
