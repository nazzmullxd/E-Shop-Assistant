'use client';
import { cloneElement, useId, type ReactElement, type ReactNode } from 'react';
import { money, units, type Product } from '@/lib/demo/model';

export function Badge({
  children,
  tone = 'neutral'
}: {
  children: ReactNode;
  tone?: 'neutral' | 'good' | 'warning' | 'danger';
}) {
  return <span className={`demo-badge demo-badge-${tone}`}>{children}</span>;
}
export function Empty({ children }: { children: ReactNode }) {
  return <div className="demo-empty">{children}</div>;
}
export function Field({
  label,
  children
}: {
  label: string;
  children: ReactElement<{ id?: string }>;
}) {
  const id = useId();
  return (
    <div className="demo-field">
      <label htmlFor={id}>{label}</label>
      {cloneElement(children, { id })}
    </div>
  );
}
export function Panel({
  title,
  description,
  children,
  action
}: {
  title: string;
  description?: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <section className="demo-panel">
      <div className="demo-panel-heading">
        <div>
          <h2>{title}</h2>
          {description && <p>{description}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}
export function ProductArt({ product }: { product: Product }) {
  return (
    <div className="demo-product-art" style={{ background: product.color }} aria-hidden="true">
      <svg viewBox="0 0 180 150" fill="none">
        <ellipse cx="90" cy="132" rx="48" ry="8" fill="#172d3420" />
        {product.art === 'bottle' ? (
          <>
            <path
              d="M77 18h26v20c0 9 18 14 18 29v56H59V67c0-15 18-20 18-29V18Z"
              fill="#ffffffdf"
              stroke="#20372f"
              strokeWidth="2"
            />
            <path d="M76 16h28v12H76z" fill="#2459c5" />
            <rect x="62" y="69" width="56" height="39" rx="3" fill="#2459c5" />
            <path d="M76 85h28M80 94h20" stroke="white" strokeWidth="3" />
          </>
        ) : product.art === 'tomato' ? (
          <>
            <circle cx="72" cy="86" r="32" fill="#c94731" />
            <circle cx="111" cy="94" r="29" fill="#df5a3d" />
            <path
              d="m66 54 6 16 10-17M102 64l8 13 11-14"
              stroke="#31583b"
              strokeWidth="7"
              strokeLinecap="round"
            />
          </>
        ) : product.art === 'bread' ? (
          <>
            <path
              d="M43 69c-8-28 26-46 47-27 21-19 55-1 47 27v54H43V69Z"
              fill="#c18a4b"
              stroke="#76502e"
              strokeWidth="2"
            />
            <path d="M58 75h64v39H58z" fill="#f6e0b6" />
            <path d="m69 83-5 23m25-23-5 23m25-23-5 23" stroke="#d8b981" strokeWidth="4" />
          </>
        ) : product.art === 'eggs' ? (
          <>
            <path d="m37 90 15-24h76l15 24-9 34H46l-9-34Z" fill="#9c9a7a" />
            <ellipse cx="65" cy="80" rx="14" ry="22" fill="#fff7df" />
            <ellipse cx="94" cy="79" rx="14" ry="22" fill="#f5e2b9" />
            <ellipse cx="122" cy="82" rx="12" ry="20" fill="#fff7df" />
            <path d="M42 99h96v25H46z" fill="#80856b" />
          </>
        ) : (
          <>
            <path
              d={product.art === 'grain' ? 'm61 26 58 0 8 99H53l8-99Z' : 'M57 24h66v101H57V24Z'}
              fill="#fff9ec"
              stroke="#6c654a"
              strokeWidth="2"
            />
            <path d="M58 66h65v42H57z" fill="#43695b" />
            <path d="M72 81h36M78 91h24" stroke="#fff9ec" strokeWidth="3" />
            <path
              d="m77 43 6 7m17-8-7 9m-4-16v17"
              stroke="#ba9d56"
              strokeWidth="3"
              strokeLinecap="round"
            />
          </>
        )}
      </svg>
      <span>SMARTSTOCK</span>
    </div>
  );
}
export function ProductSummary({ product, quantity }: { product: Product; quantity: number }) {
  return (
    <>
      <strong>{product.name}</strong>
      <small>
        {money(product.price)} / {product.unit} · {units(quantity)} available
      </small>
    </>
  );
}
export function ConfirmButton({
  children,
  onConfirm,
  danger = false
}: {
  children: ReactNode;
  onConfirm: () => void;
  danger?: boolean;
}) {
  return (
    <button
      type="button"
      className={danger ? 'demo-button demo-danger' : 'demo-button'}
      onClick={() => {
        if (window.confirm('Confirm this change to the sample demo data?')) onConfirm();
      }}
    >
      {children}
    </button>
  );
}
