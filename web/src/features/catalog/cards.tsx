import Link from 'next/link';
import { SafeProductImage } from './safe-product-image';
import type { ReactNode } from 'react';
import { formatPrice, formatCompareAt, primaryMedia } from './catalog-client.ts';
import type { CatalogProduct, CatalogVariant, CatalogCategory } from './catalog-client.ts';

function CardImage({
  src,
  name,
  category = false,
}: {
  src?: string | null;
  name: string;
  category?: boolean;
}) {
  return (
    <SafeProductImage
      src={src}
      name={name}
      className={category ? 'catalog-category-image' : 'catalog-product-image'}
      fallbackClass={category ? 'storefront-category-fallback' : 'storefront-image-fallback'}
    />
  );
}
export function CategoryCard({ category }: { category: CatalogCategory }) {
  return (
    <Link
      className="catalog-category-card"
      href={`/products?category=${encodeURIComponent(category.slug)}`}
    >
      <div className="catalog-category-image-wrap">
        <CardImage src={category.image_url} name={category.name} category />
      </div>
      <div className="ss-category-card-copy">
        <h3>{category.name}</h3>
        <p>
          {category.product_count} {category.product_count === 1 ? 'product' : 'products'}
        </p>
      </div>
      <span className="ss-category-card-arrow" aria-hidden="true">
        →
      </span>
    </Link>
  );
}
export function ProductCard({
  product,
  variant,
  available,
  actions,
}: {
  product: CatalogProduct;
  variant: CatalogVariant | null;
  available: boolean;
  actions: ReactNode;
}) {
  const price = variant ? formatPrice(variant.price, variant.currency_code) : null;
  const compareAt = formatCompareAt(variant);
  const productPath = `/products/${encodeURIComponent(product.slug)}`;
  return (
    <article className={`catalog-product-card ${!available ? 'is-out' : ''}`.trim()}>
      <div className="ss-product-card-media-link">
        <div className="catalog-product-image-wrap">
          <CardImage src={primaryMedia(product.images)} name={product.name} />
          <div className="catalog-product-status">
            {product.is_featured ? (
              <span className="ss-storefront-product-badge is-featured">Featured</span>
            ) : null}
            <span
              className={`ss-storefront-product-badge ${available ? 'is-stock' : 'is-out-of-stock'}`}
            >
              {available ? 'In stock' : 'Unavailable'}
            </span>
          </div>
        </div>
      </div>
      <div className="catalog-product-content">
        <h2 className="catalog-product-title">
          <Link className="storefront-product-link" href={productPath}>
            {product.name}
          </Link>
        </h2>
        {variant?.variant_name ? (
          <p className="ss-storefront-variant-context">
            <strong>{variant?.variant_name}</strong>
          </p>
        ) : null}
        {price ? (
          <div className="catalog-product-price-row">
            <strong className="catalog-product-price">{price}</strong>
            {variant?.unit_code ? (
              <span className="ss-storefront-price-unit">/ {variant?.unit_code}</span>
            ) : null}
            {compareAt ? <span className="catalog-product-old-price">{compareAt}</span> : null}
          </div>
        ) : (
          <div className="ss-storefront-price-notice">Select a variant to see pricing</div>
        )}
        <div className="catalog-product-form">
          <div className="catalog-product-actions">{actions}</div>
        </div>
      </div>
    </article>
  );
}
