export default function ProductDetailLoading() {
  return (
    <div
      className="container-xl storefront-page-shell ss-catalog-detail-page"
      aria-busy="true"
      aria-label="Loading product details"
    >
      <div className="ss-catalog-breadcrumb-skeleton" />
      <div className="ss-product-detail-skeleton">
        <div className="ss-product-detail-image-skeleton" />
        <div className="ss-product-detail-copy-skeleton">
          <span />
          <b />
          <i />
          <i />
          <strong />
          <em />
        </div>
      </div>
      <p className="ss-visually-hidden" role="status">
        Loading product details…
      </p>
    </div>
  );
}
