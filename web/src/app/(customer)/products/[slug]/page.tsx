import Link from 'next/link';
import { notFound } from 'next/navigation';
import { catalog } from '@/features/catalog/catalog-server';
import { ProductDetailInteractive } from '@/features/catalog/product-detail-interactive';
import { Notice } from '@/components/states';

export const dynamic = 'force-dynamic';
export default async function ProductDetail({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  let product;
  try {
    product = await catalog.product(slug);
  } catch {
    return (
      <div className="container-xl storefront-page-shell ss-catalog-detail-page">
        <nav className="ss-catalog-breadcrumb" aria-label="Breadcrumb">
          <Link href="/">Home</Link>
          <span aria-hidden="true">/</span>
          <Link href="/products">Products</Link>
        </nav>
        <Notice tone="danger">Product details are temporarily unavailable. Please retry.</Notice>
        <Link href="/products" className="ss-catalog-back-link">
          Back to products
        </Link>
      </div>
    );
  }
  if (!product) notFound();
  return (
    <div className="container-xl storefront-page-shell ss-catalog-detail-page">
      <nav className="ss-catalog-breadcrumb" aria-label="Breadcrumb">
        <Link href="/">Home</Link>
        <span aria-hidden="true">/</span>
        <Link href="/products">Products</Link>
        {product.category ? (
          <>
            <span aria-hidden="true">/</span>
            <Link href={`/products?category=${encodeURIComponent(product.category.slug)}`}>
              {product.category.name}
            </Link>
          </>
        ) : null}
        <span aria-hidden="true">/</span>
        <span aria-current="page">{product.name}</span>
      </nav>
      <ProductDetailInteractive key={product.id} product={product} />
    </div>
  );
}
