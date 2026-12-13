'use client';
import { useState } from 'react';
import { safeMediaPath } from '@/lib/route-query.ts';
export function SafeProductImage({
  src,
  name,
  className,
  fallbackClass = 'ss-media-fallback',
  decorative = false,
  eager = false,
}: {
  src?: string | null;
  name: string;
  className?: string;
  fallbackClass?: string;
  decorative?: boolean;
  eager?: boolean;
}) {
  const safeSrc = safeMediaPath(src);
  const [failed, setFailed] = useState<string | null>(null);
  if (!safeSrc || failed === safeSrc) {
    return (
      <div
        className={fallbackClass}
        role={decorative ? undefined : 'img'}
        aria-hidden={decorative || undefined}
        aria-label={decorative ? undefined : `Image unavailable for ${name}`}
      >
        <span aria-hidden="true">◇</span>
        <span className="ss-storefront-no-image-label">No image available</span>
      </div>
    );
  }
  return (
    // eslint-disable-next-line @next/next/no-img-element -- Same-origin media paths; API does not supply dimensions.
    <img
      src={safeSrc}
      className={className}
      alt={decorative ? '' : name}
      loading={eager ? 'eager' : 'lazy'}
      decoding="async"
      onError={() => setFailed(safeSrc)}
    />
  );
}
