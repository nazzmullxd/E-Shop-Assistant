'use client';
import { useMutation } from '@/lib/use-mutation';
import { TableButton } from '@/components/table-button';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useCallback, useState, type FormEvent } from 'react';
import { useManagerAuth } from '@/features/auth/manager-auth-provider';
import { canManage } from '@/features/workspace/workspace-access.ts';
import {
  createCatalogAdminClient,
  CATALOG_PERMISSIONS,
  catalogErrorMessage,
  type AdminList,
  type AdminProduct,
  type ProductForm,
  type CatalogStatus,
  type ProductSort,
} from './catalog-admin-client.ts';
import { FormField, SelectField } from '@/components/forms';
import { Notice } from '@/components/states';
import {
  DataTable,
  TableFilterBar,
  TablePager,
  TableMessage,
  StatusBadge,
  type DataColumn,
} from '@/components/admin-table';
import { FocusedDialog } from '@/components/focused-dialog';
import { ManagerIcon } from '@/features/workspace/manager-icons';
import { CategoryPicker } from './category-picker';
import { ProductFields } from './product-fields';
import { useResource } from '@/lib/use-resource';
import { resourceScope } from '@/lib/resource-state.ts';
import { useTableFilters } from '@/lib/use-table-filters';

const blank = (): ProductForm => ({
  name: '',
  slug: '',
  category_id: '',
  brand: '',
  description: '',
  ingredients: '',
  allergen_information: '',
  storage_instructions: '',
  is_perishable: false,
  requires_expiry_tracking: false,
  is_featured: false,
});
type Filters = {
  q: string;
  status: CatalogStatus;
  sort_by: ProductSort;
  category_id: string;
  featured: 'all' | 'featured' | 'not_featured';
};
const defaults: Filters = {
  q: '',
  status: 'all',
  sort_by: 'newest',
  category_id: '',
  featured: 'all',
};

export function ProductAdmin() {
  const { user, permissions, status } = useManagerAuth();
  return <ProductAdminWorkspace key={resourceScope(user?.id, permissions.join('|'), status)} />;
}
function ProductAdminWorkspace() {
  const { session, permissions, user, status } = useManagerAuth();
  const router = useRouter();
  const rights = permissions.join('|');
  const canRead = canManage(user, permissions, CATALOG_PERMISSIONS.read);
  const canWrite = canManage(user, permissions, CATALOG_PERMISSIONS.productWrite);
  const {
    draft,
    setDraft,
    filters,
    page,
    setPage,
    apply: search,
    reset,
  } = useTableFilters(defaults);
  const scope = resourceScope(user?.id, rights, filters, page);
  const load = useCallback(
    () =>
      createCatalogAdminClient(session, () => session.snapshot().permissions).products({
        ...filters,
        page,
      }),
    [session, filters, page]
  );
  const {
    data: result,
    loading,
    error: loadError,
    refresh,
  } = useResource<AdminList<AdminProduct>>({
    scope,
    enabled: status === 'authenticated' && canRead,
    load,
    describeError: catalogErrorMessage,
  });
  const [createOpen, setCreateOpen] = useState(false);
  const [form, setForm] = useState<ProductForm>(blank);
  const [actionError, setActionError] = useState('');
  const { busy: saving, run } = useMutation(resourceScope(user?.id, rights, status), {
    onError: error => setActionError(catalogErrorMessage(error)),
    onStart: () => setActionError(''),
  });
  const beginCreate = () => {
    setForm(blank());
    setActionError('');
    setCreateOpen(true);
  };
  const create = async (e: FormEvent) => {
    e.preventDefault();
    if (saving || !canWrite) return;
    await run(
      () =>
        createCatalogAdminClient(session, () => session.snapshot().permissions).createProduct(form),
      item => {
        setCreateOpen(false);
        router.push(`/manager/products/${item.id}`);
      }
    );
  };
  const columns: DataColumn<AdminProduct>[] = [
    {
      key: 'product',
      title: 'Product',
      render: product => (
        <div className="ss-product-name-cell">
          <Link href={`/manager/products/${product.id}`}>{product.name}</Link>
          <span>{product.slug}</span>
          {product.brand ? <small>{product.brand}</small> : null}
        </div>
      ),
    },
    {
      key: 'category',
      title: 'Category',
      render: product => (
        <span className="ss-product-muted">{product.category?.name ?? 'Uncategorized'}</span>
      ),
    },
    {
      key: 'publication',
      title: 'Visibility',
      render: product => (
        <StatusBadge
          label={product.is_active ? 'Published' : 'Draft'}
          tone={product.is_active ? 'success' : 'neutral'}
        />
      ),
    },
    {
      key: 'variants',
      title: 'Variants',
      align: 'center',
      render: product => <span className="ss-product-quantity">{product.variants.length}</span>,
    },
    {
      key: 'images',
      title: 'Images',
      align: 'center',
      mobileHidden: true,
      render: product => <span className="ss-product-quantity">{product.images.length}</span>,
    },
    {
      key: 'actions',
      title: 'Actions',
      align: 'end',
      render: product => (
        <Link
          className="ss-table-button ss-table-button-secondary"
          href={`/manager/products/${product.id}`}
          aria-label={`Manage ${product.name}`}
        >
          Manage
        </Link>
      ),
    },
  ];
  if (status !== 'authenticated') return null;
  if (!canRead) {
    return (
      <TableMessage
        title="Products unavailable"
        message="Your current staff permissions do not allow product catalog viewing."
        kind="restricted"
      />
    );
  }
  const hasFilters =
    filters.q !== '' ||
    filters.status !== 'all' ||
    filters.sort_by !== 'newest' ||
    filters.category_id !== '' ||
    filters.featured !== 'all';
  return (
    <div className="ss-product-admin">
      <header className="ss-product-page-heading">
        <div>
          <span className="ss-manager-eyebrow">CATALOG MANAGEMENT</span>
          <h1>Products</h1>
          <p>
            Find products, organize their details, and manage how they appear in the storefront.
          </p>
        </div>
        <div className="ss-product-head-actions">
          <TableButton
            type="button"
            variant="secondary"
            onClick={() => refresh()}
            disabled={loading}
          >
            <ManagerIcon name="refresh" size={16} />
            Refresh
          </TableButton>
          {canWrite ? (
            <TableButton type="button" variant="primary" onClick={beginCreate}>
              <ManagerIcon name="plus" size={16} />
              New product
            </TableButton>
          ) : null}
        </div>
      </header>
      <section className="ss-product-directory" aria-labelledby="ss-product-list-title">
        <div className="ss-product-directory-heading">
          <div>
            <h2 id="ss-product-list-title">Product directory</h2>
            <p>Changes to publication are handled from each product&apos;s detail page.</p>
          </div>
          <span className="ss-category-count" aria-live="polite">
            {result ? `${result.pagination.total_items.toLocaleString()} products` : 'Live catalog'}
          </span>
        </div>
        <TableFilterBar
          onSubmit={search}
          actions={
            <>
              <TableButton
                type="button"
                variant="ghost"
                onClick={reset}
                disabled={
                  loading || (!hasFilters && JSON.stringify(draft) === JSON.stringify(defaults))
                }
              >
                Reset
              </TableButton>
              <TableButton type="submit" variant="primary" disabled={loading}>
                Apply filters
              </TableButton>
            </>
          }
        >
          <FormField
            id="products-search"
            label="Search products"
            maxLength={100}
            placeholder="Name or keyword"
            value={draft.q}
            onChange={e => setDraft(f => ({ ...f, q: e.target.value }))}
          />
          <SelectField
            id="products-status"
            label="Visibility"
            value={draft.status}
            onChange={e => setDraft(f => ({ ...f, status: e.target.value as CatalogStatus }))}
          >
            <option value="all">All statuses</option>
            <option value="active">Published</option>
            <option value="inactive">Drafts</option>
          </SelectField>
          <SelectField
            id="products-sort"
            label="Sort"
            value={draft.sort_by}
            onChange={e => setDraft(f => ({ ...f, sort_by: e.target.value as ProductSort }))}
          >
            <option value="newest">Newest first</option>
            <option value="name">Name A–Z</option>
            <option value="created_oldest">Oldest first</option>
          </SelectField>
          <CategoryPicker
            id="products-category"
            label="Category"
            value={draft.category_id}
            onChange={value => setDraft(f => ({ ...f, category_id: value }))}
            emptyLabel="All categories"
          />
          <SelectField
            id="products-featured"
            label="Featured"
            value={draft.featured}
            onChange={e =>
              setDraft(f => ({ ...f, featured: e.target.value as Filters['featured'] }))
            }
          >
            <option value="all">All products</option>
            <option value="featured">Featured only</option>
            <option value="not_featured">Not featured</option>
          </SelectField>
        </TableFilterBar>
        {hasFilters ? (
          <p className="ss-category-filter-applied">
            Showing filtered catalog results from the server.
          </p>
        ) : null}
        {loading && !result ? (
          <TableMessage
            title="Loading products"
            message="Fetching the latest catalog records…"
            kind="loading"
          />
        ) : loadError ? (
          <TableMessage title="Unable to load products" message={loadError} kind="error">
            <TableButton variant="secondary" type="button" onClick={() => refresh()}>
              Try again
            </TableButton>
          </TableMessage>
        ) : null}
        {result && (loading || loadError) ? (
          <p role="status">
            Showing previously retrieved products; information may be out of date.
          </p>
        ) : null}
        {result ? (
          <>
            <DataTable
              caption="Products"
              variant="operational"
              rows={result.data}
              rowKey={item => item.id}
              columns={columns}
              emptyLabel="No products match the selected filters."
            />
            <TablePager
              label="Products"
              page={result.pagination.page}
              totalPages={result.pagination.total_pages}
              totalItems={result.pagination.total_items}
              hasNext={result.pagination.has_next}
              hasPrevious={result.pagination.has_previous}
              onPageChange={setPage}
            />
          </>
        ) : null}
      </section>
      {createOpen && canWrite ? (
        <FocusedDialog
          title="Create draft product"
          description="New products are saved as drafts. Add a valid variant before publishing."
          onClose={() => {
            if (!saving) setCreateOpen(false);
          }}
          busy={saving}
        >
          <form className="ss-product-edit-form" onSubmit={e => void create(e)}>
            {actionError ? <Notice tone="danger">{actionError}</Notice> : null}
            <ProductFields form={form} onChange={setForm} disabled={saving} />
            <div className="ss-dialog-actions">
              <TableButton
                variant="secondary"
                type="button"
                disabled={saving}
                onClick={() => setCreateOpen(false)}
              >
                Cancel
              </TableButton>
              <TableButton variant="primary" type="submit" disabled={saving}>
                {saving ? 'Creating…' : 'Create draft'}
              </TableButton>
            </div>
          </form>
        </FocusedDialog>
      ) : null}
    </div>
  );
}
