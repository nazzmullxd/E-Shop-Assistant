'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { SafeProductImage } from './safe-product-image';
import { AddToCart } from '@/features/cart/add-to-cart';
import {
  chooseVariant,
  formatPrice,
  formatStock,
  primaryMedia,
  quantityStep,
  isOrderableVariant,
  validPurchaseQuantity,
  formatCompareAt,
} from './catalog-client.ts';
import type { CatalogProduct } from './catalog-client.ts';
import { useCustomerAuth } from '@/features/auth/auth-provider';
import { takePurchaseIntent } from '@/features/auth/purchase-intent.ts';
import { safeMediaPath } from '@/lib/route-query.ts';

function amountLabel(value: string | number) {
  const amount = Number(value);
  return Number.isFinite(amount)
    ? new Intl.NumberFormat('en-BD', { maximumFractionDigits: 3 }).format(amount)
    : String(value);
}

export function ProductDetailInteractive({ product }: { product: CatalogProduct }) {
  const { status } = useCustomerAuth();
  const [restoreNotice, setRestoreNotice] = useState('');
  const firstVariant = chooseVariant(product.variants);
  const [variantId, setVariantId] = useState(firstVariant?.id ?? 0);
  const selected = product.variants.find(variant => variant.id === variantId) || null;
  const step = quantityStep(selected);
  const [quantity, setQuantity] = useState(String(step));
  const images = product.images.filter(image => safeMediaPath(image.url));
  const [imageId, setImageId] = useState<number | null>(
    images.find(image => image.is_primary)?.id ?? images[0]?.id ?? null
  );
  const activeImage = images.find(image => image.id === imageId) ?? null;
  const mainImage = safeMediaPath(activeImage?.url) || primaryMedia(product.images);
  const available = selected?.is_available === true;
  const stock = Number(selected?.available_quantity ?? 0);
  const orderable = isOrderableVariant(selected);
  const quantityNumber = Number(quantity);
  const validQuantity = validPurchaseQuantity(selected, quantityNumber);
  const price = selected ? formatPrice(selected.price, selected.currency_code) : null;
  const compareAt = formatCompareAt(selected);
  const quantityError = !selected
    ? 'Choose an available product option.'
    : !available
      ? 'This option is currently unavailable.'
      : stock < step
        ? `Available stock is below the minimum order quantity (${amountLabel(step)} ${selected.unit_code}).`
        : !validQuantity
          ? `Enter a quantity from ${amountLabel(step)} to ${amountLabel(selected.available_quantity)} ${selected.unit_code}.`
          : '';

  /* eslint-disable react-hooks/set-state-in-effect -- Restore the purchase selection from browser session storage after authentication. */
  useEffect(() => {
    if (status !== 'authenticated') return;
    try {
      const intent = takePurchaseIntent(window.sessionStorage, `/products/${product.slug}`);
      if (!intent) return;
      const variant = product.variants.find(item => item.id === intent.variantId);
      if (!variant) {
        setRestoreNotice('Your previous option is no longer listed. Choose another option.');
        return;
      }
      setVariantId(variant.id);
      setQuantity(String(intent.quantity));
      setRestoreNotice(
        'Your previous selection has been restored. Review the current price and availability, then add it to your cart.'
      );
    } catch {
      /* No storage access: continue with normal product selection. */
    }
  }, [status, product]);
  /* eslint-enable react-hooks/set-state-in-effect */

  const changeVariant = (id: number) => {
    const next = product.variants.find(variant => variant.id === id) || null;
    setVariantId(id);
    setQuantity(String(quantityStep(next)));
  };
  const adjustQuantity = (direction: -1 | 1) => {
    if (!selected || !orderable) return;
    const current = Number(quantity);
    const base = Number.isFinite(current) && current >= step ? current : 0;
    const raw = Math.min(stock, Math.max(step, base + step * direction));
    const next = selected.allow_fractional_quantity
      ? Math.round(raw * 1000) / 1000
      : Math.round(raw);
    setQuantity(String(next));
  };

  return (
    <div className="ss-product-detail-page-content">
      <article className="ss-product-detail">
        <section className="ss-product-gallery" aria-label="Product image gallery">
          <div className="ss-product-gallery-main">
            <SafeProductImage
              key={mainImage || 'missing'}
              src={mainImage}
              name={activeImage?.alt_text || product.name}
              fallbackClass="ss-product-gallery-fallback"
              eager
            />
            {images.length > 1 ? (
              <span className="ss-product-image-count">
                {Math.max(0, images.findIndex(image => image.id === imageId) + 1)} / {images.length}
              </span>
            ) : null}
          </div>
          {images.length > 1 ? (
            <div className="ss-product-gallery-thumbnails" aria-label="Choose product image">
              {images.map((image, index) => (
                <button
                  type="button"
                  key={image.id}
                  className={`ss-product-gallery-thumb ${image.id === imageId ? 'is-active' : ''}`}
                  aria-label={`Show product image ${index + 1}${image.alt_text ? `: ${image.alt_text}` : ''}`}
                  aria-pressed={image.id === imageId}
                  onClick={() => setImageId(image.id)}
                >
                  <SafeProductImage src={safeMediaPath(image.url)} name={product.name} decorative />
                </button>
              ))}
            </div>
          ) : null}
        </section>

        <section className="ss-product-purchase" aria-labelledby="ss-product-title">
          <div className="ss-product-eyebrows">
            {product.category ? (
              <Link
                href={`/products?category=${encodeURIComponent(product.category.slug)}`}
                className="ss-product-category-link"
              >
                {product.category.name}
              </Link>
            ) : (
              <span className="ss-product-category-link">Product</span>
            )}
            {product.is_featured ? (
              <span className="ss-product-featured-label">Featured</span>
            ) : null}
          </div>
          {product.brand ? <p className="ss-product-brand">{product.brand}</p> : null}
          <h1 id="ss-product-title">{product.name}</h1>
          {product.description ? (
            <p className="ss-product-description">{product.description}</p>
          ) : null}

          <div className="ss-product-price-block" aria-live="polite">
            <div className="ss-product-price-line">
              <strong>{price || 'Price unavailable'}</strong>
              {compareAt ? <del>{compareAt}</del> : null}
            </div>
            {selected ? (
              <span className="ss-product-price-unit">per {selected.unit_code}</span>
            ) : null}
          </div>

          <div
            className={`ss-product-stock-state ${orderable ? 'is-available' : 'is-unavailable'}`}
            role="status"
          >
            <span className="ss-product-stock-dot" aria-hidden="true" />
            <span>{formatStock(selected)}</span>
          </div>

          {restoreNotice ? (
            <p className="ss-ui14-intent" role="status">
              {restoreNotice}
            </p>
          ) : null}
          {product.variants.length ? (
            <div className="ss-product-purchase-options">
              <label className="ss-product-option-label" htmlFor="ss-product-variant">
                Choose product option
              </label>
              <select
                id="ss-product-variant"
                className="ss-product-variant-select"
                value={variantId}
                onChange={event => changeVariant(Number(event.target.value))}
              >
                {product.variants.map(variant => {
                  const variantPrice = formatPrice(variant.price, variant.currency_code);
                  return (
                    <option value={variant.id} key={variant.id}>
                      {variant.variant_name} · {variantPrice || 'Price unavailable'} /{' '}
                      {variant.unit_code}
                      {variant.is_available ? '' : ' · Unavailable'}
                    </option>
                  );
                })}
              </select>
              {selected?.package_content_quantity != null && selected.package_content_unit_code ? (
                <p className="ss-product-package-info">
                  Package content: {amountLabel(selected.package_content_quantity)}{' '}
                  {selected.package_content_unit_code}
                </p>
              ) : null}

              <div className="ss-product-quantity-block">
                <div className="ss-product-quantity-heading">
                  <label className="ss-product-option-label" htmlFor="ss-product-quantity">
                    Quantity
                  </label>
                  {selected ? <span>Unit: {selected.unit_code}</span> : null}
                </div>
                <div className="ss-product-quantity-control">
                  <button
                    type="button"
                    aria-label="Decrease quantity"
                    onClick={() => adjustQuantity(-1)}
                    disabled={
                      !orderable || (Number.isFinite(quantityNumber) && quantityNumber <= step)
                    }
                  >
                    −
                  </button>
                  <input
                    id="ss-product-quantity"
                    type="number"
                    inputMode="decimal"
                    min={step}
                    max={selected?.available_quantity ?? undefined}
                    step={step}
                    value={quantity}
                    onChange={event => setQuantity(event.target.value)}
                    disabled={!orderable}
                    aria-invalid={Boolean(selected && available && !validQuantity)}
                    aria-describedby={
                      quantityError
                        ? 'ss-product-quantity-help ss-product-quantity-error'
                        : 'ss-product-quantity-help'
                    }
                  />
                  <button
                    type="button"
                    aria-label="Increase quantity"
                    onClick={() => adjustQuantity(1)}
                    disabled={
                      !orderable || (Number.isFinite(quantityNumber) && quantityNumber >= stock)
                    }
                  >
                    +
                  </button>
                </div>
                <p id="ss-product-quantity-help" className="ss-product-quantity-help">
                  {selected?.allow_fractional_quantity
                    ? 'Fractional quantities are supported in 0.001 increments.'
                    : 'Whole-number quantities only.'}
                  {selected
                    ? ` Maximum currently available: ${amountLabel(selected.available_quantity)} ${selected.unit_code}.`
                    : ''}
                </p>
                {quantityError ? (
                  <p
                    id="ss-product-quantity-error"
                    className="ss-product-quantity-error"
                    role="status"
                  >
                    {quantityError}
                  </p>
                ) : null}
              </div>

              <div className="ss-product-purchase-actions">
                {selected ? (
                  <AddToCart
                    variant={selected}
                    valid={validQuantity}
                    productName={product.name}
                    returnTo={`/products/${product.slug}`}
                    quantity={quantityNumber}
                  />
                ) : (
                  <button className="ss-product-add-disabled" type="button" disabled>
                    {!available ? 'Currently unavailable' : 'Enter a valid quantity'}
                  </button>
                )}
                <Link className="ss-product-view-cart" href="/cart">
                  View cart
                </Link>
              </div>
              <p className="ss-product-purchase-note">
                Availability and the final price are checked again by the server when you add this
                item to your cart.
              </p>
            </div>
          ) : (
            <div className="ss-product-no-variants" role="status">
              No orderable product options are currently listed.
            </div>
          )}
        </section>
      </article>

      {product.ingredients || product.allergen_information || product.storage_instructions ? (
        <section className="ss-product-information" aria-labelledby="ss-product-information-title">
          <div className="ss-product-information-heading">
            <span>More information</span>
            <h2 id="ss-product-information-title">Product details</h2>
          </div>
          <div className="ss-product-information-grid">
            {product.ingredients ? (
              <section>
                <h3>Ingredients</h3>
                <p>{product.ingredients}</p>
              </section>
            ) : null}
            {product.allergen_information ? (
              <section>
                <h3>Allergen information</h3>
                <p>{product.allergen_information}</p>
              </section>
            ) : null}
            {product.storage_instructions ? (
              <section>
                <h3>Storage instructions</h3>
                <p>{product.storage_instructions}</p>
              </section>
            ) : null}
          </div>
        </section>
      ) : null}
    </div>
  );
}
