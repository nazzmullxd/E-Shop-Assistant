'use client';
import { useMutation } from '@/lib/use-mutation';
import { TableButton } from '@/components/table-button';

import { resourceScope } from '@/lib/resource-state.ts';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { useEffect, useState, type FormEvent, type KeyboardEvent } from 'react';
import { useManagerAuth } from '@/features/auth/manager-auth-provider';
import { canManage } from '@/features/workspace/workspace-access.ts';
import {
  CATALOG_PERMISSIONS,
  createCatalogAdminClient,
  positiveCatalogId,
  catalogErrorMessage,
  type AdminProduct,
  type ProductForm,
} from './catalog-admin-client.ts';
import { Notice } from '@/components/states';
import { StatusBadge, TableMessage } from '@/components/admin-table';
import { ConfirmationDialog } from '@/components/focused-dialog';
import { ManagerIcon } from '@/features/workspace/manager-icons';
import { ProductFields } from './product-fields';
import { ProductVariants } from './product-variants';
import { ProductImages } from './product-images';

type ProductTab = 'overview' | 'variants' | 'images';
function formFrom(product: AdminProduct): ProductForm {
  return {
    name: product.name,
    slug: product.slug,
    category_id: product.category_id == null ? '' : String(product.category_id),
    brand: product.brand ?? '',
    description: product.description ?? '',
    ingredients: product.ingredients ?? '',
    allergen_information: product.allergen_information ?? '',
    storage_instructions: product.storage_instructions ?? '',
    is_perishable: product.is_perishable,
    requires_expiry_tracking: product.requires_expiry_tracking,
    is_featured: product.is_featured,
  };
}
export function ProductDetails() {
  const { id } = useParams<{ id: string }>();
  const { user, permissions, status } = useManagerAuth();
  return (
    <ProductWorkspace
      key={resourceScope(user?.id, permissions.join('|'), status, id)}
      routeId={id}
    />
  );
}
function ProductWorkspace({ routeId }: { routeId: string }) {
  const { session, permissions, user, status } = useManagerAuth();
  const rights = permissions.join('|');
  let id: number | null = null;
  try {
    id = positiveCatalogId(routeId);
  } catch {
    id = null;
  }
  const productId = id;
  const canRead = canManage(user, permissions, CATALOG_PERMISSIONS.read);
  const canEdit = canManage(user, permissions, CATALOG_PERMISSIONS.productWrite);
  const canPublish = canManage(user, permissions, CATALOG_PERMISSIONS.publish);
  const [product, setProduct] = useState<AdminProduct | null>(null);
  const [form, setForm] = useState<ProductForm | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [actionError, setActionError] = useState('');
  const [success, setSuccess] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [tab, setTab] = useState<ProductTab>('overview');
  const [confirmPublish, setConfirmPublish] = useState<boolean | null>(null);
  const { busy: ownBusy, run } = useMutation(resourceScope(user?.id, rights, status, productId), {
    onError: err => setActionError(catalogErrorMessage(err)),
    onStart: () => {
      setActionError('');
      setSuccess('');
    },
  });
  const [childBusy, setChildBusy] = useState(false);
  const busy = ownBusy || childBusy;
  /* eslint-disable react-hooks/set-state-in-effect -- Load the permission-scoped product and clear the previous resource. */
  useEffect(() => {
    if (status !== 'authenticated' || !canRead) {
      setProduct(null);
      setLoading(false);
      return;
    }
    if (productId === null) {
      setLoading(false);
      setError('Invalid product ID.');
      return;
    }
    let active = true;
    setLoading(true);
    setError('');
    setProduct(null);
    setForm(null);
    void createCatalogAdminClient(session, () => permissions)
      .product(productId)
      .then(record => {
        if (active) {
          setProduct(record);
          setForm(formFrom(record));
        }
      })
      .catch(err => {
        if (active) setError(catalogErrorMessage(err));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [productId, session, status, rights, canRead, refresh]);
  /* eslint-enable react-hooks/set-state-in-effect */
  async function save(e: FormEvent) {
    e.preventDefault();
    if (busy || !canEdit || !form || productId === null) return;
    await run(
      () =>
        createCatalogAdminClient(session, () => session.snapshot().permissions).updateProduct(
          productId,
          form
        ),
      updated => {
        setProduct(updated);
        setForm(formFrom(updated));
        setSuccess('Product details saved.');
      }
    );
  }
  async function setPublished(active: boolean) {
    if (busy || !canPublish || productId === null) return;
    await run(
      () =>
        createCatalogAdminClient(session, () => session.snapshot().permissions).setPublished(
          productId,
          active
        ),
      updated => {
        setProduct(updated);
        setForm(formFrom(updated));
        setSuccess(active ? 'Product published.' : 'Product unpublished.');
      },
      () => setConfirmPublish(null)
    );
  }
  if (status !== 'authenticated') return null;
  if (!canRead) {
    return (
      <TableMessage
        kind="restricted"
        title="Product unavailable"
        message="Your current staff permissions do not allow catalog product viewing."
      />
    );
  }
  if (productId === null) return <Notice tone="danger">Invalid product ID.</Notice>;
  const hasActiveDefault = !!product?.variants.some(v => v.is_active && v.is_default);
  const tabs: { id: ProductTab; label: string; count?: number }[] = [
    { id: 'overview', label: 'Overview' },
    { id: 'variants', label: 'Variants', count: product?.variants.length },
    { id: 'images', label: 'Images', count: product?.images.length },
  ];
  function tabKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (busy) return;
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    const index = tabs.findIndex(item => item.id === tab);
    const next =
      event.key === 'Home'
        ? 0
        : event.key === 'End'
          ? tabs.length - 1
          : event.key === 'ArrowRight'
            ? (index + 1) % tabs.length
            : (index + tabs.length - 1) % tabs.length;
    event.preventDefault();
    setTab(tabs[next].id);
    const target = event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]')[next];
    target?.focus();
  }
  return (
    <div className="ss-product-detail">
      <header className="ss-product-page-heading">
        <div>
          <Link href="/manager/products" className="ss-product-back">
            ← Product directory
          </Link>
          <span className="ss-manager-eyebrow">PRODUCT WORKSPACE</span>
          <h1>{product?.name ?? 'Product details'}</h1>
          <div className="ss-product-heading-subtitle">
            {product ? (
              <>
                <span>{product.slug}</span>
                <StatusBadge
                  label={product.is_active ? 'Published' : 'Draft'}
                  tone={product.is_active ? 'success' : 'neutral'}
                />
              </>
            ) : (
              <span>Catalog product</span>
            )}
          </div>
        </div>
        <TableButton
          type="button"
          variant="secondary"
          disabled={loading || busy}
          onClick={() => setRefresh(v => v + 1)}
        >
          <ManagerIcon name="refresh" size={16} />
          Refresh
        </TableButton>
      </header>
      {success ? <Notice tone="success">{success}</Notice> : null}
      {actionError ? <Notice tone="danger">{actionError}</Notice> : null}
      {loading ? (
        <TableMessage
          kind="loading"
          title="Loading product"
          message="Fetching the latest product, variants and image information…"
        />
      ) : error ? (
        <TableMessage kind="error" title="Unable to load product" message={error}>
          <TableButton type="button" variant="secondary" onClick={() => setRefresh(v => v + 1)}>
            Try again
          </TableButton>
        </TableMessage>
      ) : product && form ? (
        <>
          <nav
            className="ss-product-tabbar"
            role="tablist"
            aria-label="Product administration sections"
            onKeyDown={tabKeyDown}
          >
            {tabs.map(item => (
              <button
                key={item.id}
                type="button"
                role="tab"
                id={`ss-product-tab-${item.id}`}
                aria-controls={`ss-product-panel-${item.id}`}
                aria-selected={tab === item.id}
                tabIndex={tab === item.id ? 0 : -1}
                className={tab === item.id ? 'ss-product-tab is-active' : 'ss-product-tab'}
                aria-disabled={busy}
                onClick={() => {
                  if (!busy) setTab(item.id);
                }}
              >
                {item.label}
                {item.count !== undefined ? <span>{item.count}</span> : null}
              </button>
            ))}
          </nav>
          {tab === 'overview' ? (
            <div
              role="tabpanel"
              id="ss-product-panel-overview"
              aria-labelledby="ss-product-tab-overview"
              className="ss-product-overview-layout"
            >
              <section className="ss-product-surface">
                <div className="ss-product-surface-heading">
                  <h2>Product information</h2>
                  <p>Update the details shown in the customer-facing catalog.</p>
                </div>
                <form className="ss-product-edit-form" onSubmit={e => void save(e)}>
                  <ProductFields
                    form={form}
                    onChange={setForm}
                    editing
                    disabled={!canEdit || busy}
                  />
                  {canEdit ? (
                    <div className="ss-product-form-actions">
                      <TableButton type="submit" variant="primary" disabled={busy}>
                        {busy ? 'Saving…' : 'Save changes'}
                      </TableButton>
                    </div>
                  ) : (
                    <p className="ss-product-permission-note">
                      Read only — product editing permission is required.
                    </p>
                  )}
                </form>
              </section>
              <aside
                className="ss-product-surface ss-product-publication"
                aria-labelledby="ss-publication-title"
              >
                <div className="ss-product-surface-heading">
                  <h2 id="ss-publication-title">Publication</h2>
                  <p>Manage storefront visibility separately from product metadata.</p>
                </div>
                <div className="ss-product-publish-status">
                  <StatusBadge
                    label={product.is_active ? 'Published' : 'Draft'}
                    tone={product.is_active ? 'success' : 'neutral'}
                  />
                  <p>
                    {product.is_active
                      ? 'This product is currently available for listing subject to other backend catalog rules.'
                      : 'This product has not yet been published to the storefront.'}
                  </p>
                </div>
                <div className="ss-product-publish-checks">
                  <h3>Publication readiness</h3>
                  <div>
                    <span>{hasActiveDefault ? '✓' : '!'}</span>
                    <p>
                      {hasActiveDefault
                        ? 'An active default variant is present.'
                        : 'Add an active default variant before publishing.'}
                    </p>
                  </div>
                  <div>
                    <span>{product.category_id !== null ? '✓' : '!'}</span>
                    <p>
                      {product.category_id !== null
                        ? 'A category has been selected.'
                        : 'No category selected. FastAPI will validate category requirements.'}
                    </p>
                  </div>
                </div>
                {canPublish ? (
                  <TableButton
                    type="button"
                    variant={product.is_active ? 'danger' : 'primary'}
                    disabled={busy || (!product.is_active && !hasActiveDefault)}
                    onClick={() => setConfirmPublish(!product.is_active)}
                  >
                    {product.is_active ? 'Unpublish product' : 'Publish product'}
                  </TableButton>
                ) : (
                  <p className="ss-product-permission-note">
                    Publication permission is required to change visibility.
                  </p>
                )}
                <p className="ss-product-permission-note">
                  FastAPI makes the final decision on variants, category state and concurrent
                  changes. These checks are guidance, not a bypass.
                </p>
              </aside>
            </div>
          ) : null}
          {tab === 'variants' ? (
            <section
              role="tabpanel"
              id="ss-product-panel-variants"
              aria-labelledby="ss-product-tab-variants"
              className="ss-product-surface"
            >
              <ProductVariants
                productId={productId}
                onBusyChange={setChildBusy}
                onChanged={() => {
                  setSuccess('Variant changes saved.');
                  setRefresh(n => n + 1);
                }}
              />
            </section>
          ) : null}
          {tab === 'images' ? (
            <section
              role="tabpanel"
              id="ss-product-panel-images"
              aria-labelledby="ss-product-tab-images"
              className="ss-product-surface"
            >
              <ProductImages
                productId={productId}
                onBusyChange={setChildBusy}
                onChanged={() => {
                  setSuccess('Image changes saved.');
                  setRefresh(n => n + 1);
                }}
              />
            </section>
          ) : null}
          {confirmPublish !== null ? (
            <ConfirmationDialog
              intent={confirmPublish ? 'primary' : 'danger'}
              title={confirmPublish ? 'Publish product?' : 'Unpublish product?'}
              description={
                confirmPublish
                  ? 'FastAPI will validate the product and its default variant before making it available to customers.'
                  : 'This product will be removed from the published catalog. Existing orders remain unchanged.'
              }
              confirmText={confirmPublish ? 'Publish product' : 'Unpublish product'}
              busy={busy}
              onCancel={() => setConfirmPublish(null)}
              onConfirm={() => void setPublished(confirmPublish)}
            />
          ) : null}
        </>
      ) : null}
    </div>
  );
}
