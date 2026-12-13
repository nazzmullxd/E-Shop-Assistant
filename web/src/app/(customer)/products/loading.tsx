export default function ProductsLoading() {
  return (
    <div
      className="container-xl storefront-page-shell ss-catalog-page"
      aria-busy="true"
      aria-label="Loading product catalog"
    >
      <div className="ss-catalog-heading-skeleton">
        <span />
        <i />
      </div>
      <div className="ss-catalog-toolbar-skeleton">
        <span />
        <span />
        <span />
      </div>
      <div className="ss-catalog-grid-skeleton">
        {Array.from({ length: 8 }, (_, index) => (
          <div className="ss-catalog-card-skeleton" key={index}>
            <span />
            <i />
            <b />
          </div>
        ))}
      </div>
      <p className="ss-visually-hidden" role="status">
        Loading products…
      </p>
    </div>
  );
}
