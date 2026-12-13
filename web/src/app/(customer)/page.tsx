import Link from 'next/link';
import { catalog } from '@/features/catalog/catalog-server';
import { CategoryCard } from '@/features/catalog/cards';
import { ProductTile } from '@/features/catalog/product-tile';
import { EmptyState, Notice } from '@/components/states';
import { StorefrontIcon } from '@/features/storefront/storefront-icons';

export const dynamic = 'force-dynamic';

export default async function Home() {
  const demoHosted =
    process.env.SMARTSTOCK_FRONTEND_ONLY === '1' || process.env.SMARTSTOCK_PREVIEW_ONLY === '1';
  // Sections fail independently; a catalog outage must not replace the whole homepage.
  const [categoriesResult, productsResult] = await Promise.allSettled([
    catalog.categories(),
    catalog.products({ page: 1, pageSize: 8, sortBy: 'featured' }),
  ]);
  const categories = categoriesResult.status === 'fulfilled' ? categoriesResult.value : [];
  const products = productsResult.status === 'fulfilled' ? productsResult.value.data : [];
  return (
    <div className="ss-storefront-home">
      <section className="ss-home-hero" aria-labelledby="ss-home-title">
        <div className="ss-storefront-width ss-home-hero-grid">
          <div className="ss-home-hero-copy">
            <span className="ss-home-eyebrow">
              <span aria-hidden="true" className="ss-home-eyebrow-dot" /> SMARTSTOCK CUSTOMER PORTAL
            </span>
            <h1 id="ss-home-title">
              Product ordering, <span>made simpler.</span>
            </h1>
            <p>
              Discover available products, compare variants, and place your next business order in
              one straightforward workspace.
            </p>
            <div className="ss-home-hero-actions">
              <Link href={demoHosted ? '/demo' : '/products'} className="ss-home-primary-action">
                {demoHosted ? 'Try interactive demo' : 'Browse products'}{' '}
                <StorefrontIcon name="arrow" size={19} />
              </Link>
              <a href="#ss-home-categories" className="ss-home-secondary-action">
                Explore categories <StorefrontIcon name="chevron" size={17} />
              </a>
            </div>
            <div className="ss-home-hero-footnote">
              <StorefrontIcon name="shield" size={17} />
              <span>Prices, quantities and order status are provided by SmartStock.</span>
            </div>
          </div>
          <div className="ss-home-journey" aria-label="How SmartStock ordering works">
            <div className="ss-home-journey-heading">
              <span>HOW IT WORKS</span>
              <span className="ss-home-journey-chip">01 — 03</span>
            </div>
            <ol className="ss-home-journey-list">
              <li>
                <span className="ss-home-journey-icon">
                  <StorefrontIcon name="search" size={22} />
                </span>
                <span>
                  <strong>Discover products</strong>
                  <small>Search the published catalog and browse categories.</small>
                </span>
                <span className="ss-home-step">01</span>
              </li>
              <li>
                <span className="ss-home-journey-icon">
                  <StorefrontIcon name="box" size={22} />
                </span>
                <span>
                  <strong>Choose a variant</strong>
                  <small>Review the available unit, price and stock information.</small>
                </span>
                <span className="ss-home-step">02</span>
              </li>
              <li>
                <span className="ss-home-journey-icon">
                  <StorefrontIcon name="clipboard" size={22} />
                </span>
                <span>
                  <strong>Manage your orders</strong>
                  <small>Checkout with Cash on Delivery and follow order updates.</small>
                </span>
                <span className="ss-home-step">03</span>
              </li>
            </ol>
            <div className="ss-home-journey-bottom">
              <span className="ss-home-small-mark" aria-hidden="true">
                <StorefrontIcon name="sparkle" size={19} />
              </span>{' '}
              Your catalog, cart and order history in one place.
            </div>
          </div>
        </div>
      </section>
      <div className="ss-storefront-width ss-home-sections">
        <section
          id="ss-home-categories"
          className="ss-home-section"
          aria-labelledby="ss-home-category-title"
        >
          <div className="ss-home-heading">
            <div>
              <span className="ss-home-kicker">DISCOVER</span>
              <h2 id="ss-home-category-title">Browse by category</h2>
              <p>Find products organized by the categories available in the catalog.</p>
            </div>
            <Link href="/products" className="ss-home-section-link">
              View all products <StorefrontIcon name="arrow" size={18} />
            </Link>
          </div>
          {categoriesResult.status === 'rejected' ? (
            <div className="ss-home-feedback">
              <Notice tone="warning">
                Categories could not be loaded. You can still{' '}
                <Link href="/products">browse the catalog</Link> or refresh this page.
              </Notice>
            </div>
          ) : categories.length ? (
            <div className="catalog-category-grid ss-home-category-grid">
              {categories.slice(0, 6).map(c => (
                <CategoryCard key={c.id} category={c} />
              ))}
            </div>
          ) : (
            <div className="ss-home-feedback">
              <EmptyState
                title="No categories published"
                message="Categories will appear once they are available in the catalog."
                actionHref="/products"
                actionLabel="Browse products"
              />
            </div>
          )}
        </section>
        <section className="ss-home-section" aria-labelledby="ss-home-products-title">
          <div className="ss-home-heading">
            <div>
              <span className="ss-home-kicker">FROM THE CATALOG</span>
              <h2 id="ss-home-products-title">Featured products</h2>
              <p>
                Explore current catalog listings, with pricing and availability from the server.
              </p>
            </div>
            <Link href="/products" className="ss-home-section-link">
              Browse the catalog <StorefrontIcon name="arrow" size={18} />
            </Link>
          </div>
          {productsResult.status === 'rejected' ? (
            <div className="ss-home-feedback">
              <Notice tone="warning">
                Products could not be loaded right now. Please retry or{' '}
                <Link href="/products">open the catalog</Link>.
              </Notice>
            </div>
          ) : products.length ? (
            <div className="catalog-product-grid ss-home-product-grid">
              {products.map(product => (
                <ProductTile key={product.id} product={product} />
              ))}
            </div>
          ) : (
            <div className="ss-home-feedback">
              <EmptyState
                title="No products published"
                message="Product listings will appear when they are available in the catalog."
                actionHref="/products"
                actionLabel="Open catalog"
              />
            </div>
          )}
        </section>
        <section className="ss-home-closing">
          <div>
            <span className="ss-home-kicker">READY TO EXPLORE?</span>
            <h2>Find what your business needs.</h2>
            <p>
              Search the catalog, review variants, and start an order whenever you&apos;re ready.
            </p>
          </div>
          <Link href="/products" className="ss-home-primary-action">
            Explore all products <StorefrontIcon name="arrow" size={19} />
          </Link>
        </section>
      </div>
    </div>
  );
}
