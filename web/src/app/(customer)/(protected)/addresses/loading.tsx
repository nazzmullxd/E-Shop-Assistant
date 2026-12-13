export default function Loading() {
  return (
    <div className="ss-account-page ss-addresses-page" aria-busy="true">
      <div className="ss-account-width">
        <header className="ss-account-heading">
          <div>
            <span className="ss-account-eyebrow">Customer account</span>
            <h1>Saved addresses</h1>
            <p>Loading your saved delivery details…</p>
          </div>
        </header>
        <div className="ss-account-nav" aria-hidden="true">
          <span>Saved addresses</span>
          <span>My orders</span>
          <span>AI assistant</span>
        </div>
        <div className="ss-address-card-grid">
          <div className="ss-address-skeleton">
            <i />
            <i />
            <i />
            <i />
          </div>
          <div className="ss-address-skeleton">
            <i />
            <i />
            <i />
            <i />
          </div>
        </div>
      </div>
    </div>
  );
}
