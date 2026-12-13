'use client';
export default function GlobalError({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html lang="en">
      <body>
        <main id="main-content" className="container-xl storefront-page-shell">
          <section className="surface-card">
            <h1 className="h4 fw-bold">Unable to display SmartStock</h1>
            <p>Reload this page or try again.</p>
            <button type="button" className="btn btn-smartstock" onClick={reset}>
              Try again
            </button>
          </section>
        </main>
      </body>
    </html>
  );
}
