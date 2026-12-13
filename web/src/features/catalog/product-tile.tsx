import Link from 'next/link';
import { ProductCard } from './cards';
import { AddToCart } from '@/features/cart/add-to-cart';
import { chooseVariant, isOrderableVariant, validPurchaseQuantity } from './catalog-client.ts';
import type { CatalogProduct } from './catalog-client.ts';

export function ProductTile({ product }: { product: CatalogProduct }) {
  const preferredVariant = chooseVariant(product.variants);
  const sellableVariants = product.variants.filter(isOrderableVariant);
  const sellableChoice = isOrderableVariant(preferredVariant)
    ? preferredVariant
    : chooseVariant(sellableVariants);
  const variant = sellableChoice || preferredVariant;
  const inStock = sellableVariants.length > 0;
  // The listing quick-add control always requests one unit. If less than one unit is
  // available (e.g. a fractional stock line), send the customer to the quantity picker.
  const canQuickAdd = validPurchaseQuantity(sellableChoice, 1);
  const productPath = `/products/${encodeURIComponent(product.slug)}`;
  return (
    <ProductCard
      product={product}
      variant={variant}
      available={inStock}
      actions={
        canQuickAdd && variant ? (
          <AddToCart variant={variant} returnTo={productPath} productName={product.name} />
        ) : inStock ? (
          <Link className="btn btn-outline-primary" href={productPath}>
            Choose quantity
          </Link>
        ) : (
          <span className="storefront-muted small">Currently unavailable</span>
        )
      }
    />
  );
}
