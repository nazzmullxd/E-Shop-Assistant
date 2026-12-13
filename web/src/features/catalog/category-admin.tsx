'use client';
import { useMutation } from '@/lib/use-mutation';
import { TableButton } from '@/components/table-button';

import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import { useManagerAuth } from '@/features/auth/manager-auth-provider';
import { canManage } from '@/features/workspace/workspace-access.ts';
import {
  createCatalogAdminClient,
  CATALOG_PERMISSIONS,
  catalogErrorMessage,
  type AdminCategory,
  type AdminList,
  type CategoryForm,
  type CatalogStatus,
  type CategorySort,
} from './catalog-admin-client.ts';
import { FormField, TextareaField } from '@/components/forms';
import { Notice } from '@/components/states';
import {
  DataTable,
  TableFilterBar,
  TableMessage,
  TablePager,
  StatusBadge,
  type DataColumn,
} from '@/components/admin-table';
import { FocusedDialog } from '@/components/focused-dialog';
import { ManagerIcon } from '@/features/workspace/manager-icons';
import { CategoryPicker } from './category-picker';
import { useResource } from '@/lib/use-resource';
import { resourceScope } from '@/lib/resource-state.ts';
import { useTableFilters } from '@/lib/use-table-filters';

const emptyCategory: CategoryForm = {
  name: '',
  slug: '',
  parent_id: '',
  description: '',
  image_url: '',
  sort_order: 0,
  is_featured: false,
  is_active: false,
};
type Filters = { q: string; status: CatalogStatus; sort_by: CategorySort; parent_id: string };
const defaultFilters: Filters = { q: '', status: 'all', sort_by: 'sort_order', parent_id: '' };

export function CategoryAdmin() {
  const { user, permissions, status } = useManagerAuth();
  return <CategoryAdminWorkspace key={resourceScope(user?.id, permissions.join('|'), status)} />;
}
function CategoryAdminWorkspace() {
  const { session, permissions, user, status } = useManagerAuth();
  const rights = permissions.join('|');
  const canRead = canManage(user, permissions, CATALOG_PERMISSIONS.read);
  const canWrite = canManage(user, permissions, CATALOG_PERMISSIONS.categoryWrite);
  const {
    draft,
    setDraft,
    filters,
    page,
    setPage,
    apply,
    reset: clearFilters,
  } = useTableFilters(defaultFilters);
  const scope = resourceScope(user?.id, rights, filters, page);
  const load = useCallback(() => {
    const api = createCatalogAdminClient(session, () => session.snapshot().permissions);
    return api.categories({ ...filters, page });
  }, [session, filters, page]);
  const {
    data,
    loading,
    error: loadError,
    refresh,
  } = useResource<AdminList<AdminCategory>>({
    scope,
    enabled: status === 'authenticated' && canRead,
    load,
    describeError: catalogErrorMessage,
    retain: false,
  });
  const [parentLookup, setParentLookup] = useState<{
    source: AdminList<AdminCategory>;
    names: Record<number, string>;
  } | null>(null);
  const [editor, setEditor] = useState<'create' | number | null>(null);
  const [form, setForm] = useState<CategoryForm>({ ...emptyCategory });
  const [editLoad, setEditLoad] = useState<'idle' | 'loading' | 'failed'>('idle');
  const [editAttempt, setEditAttempt] = useState(0);
  const [feedback, setFeedback] = useState('');
  const [actionError, setActionError] = useState('');
  const { busy: saving, run } = useMutation(resourceScope(user?.id, rights, status), {
    onError: error => setActionError(catalogErrorMessage(error)),
    onStart: () => {
      setFeedback('');
      setActionError('');
    },
  });

  /* eslint-disable react-hooks/set-state-in-effect -- Initialize asynchronous parent-name enrichment for the loaded category page. */
  useEffect(() => {
    if (!data || status !== 'authenticated') return;
    let active = true;
    const known = Object.fromEntries(data.data.map(item => [item.id, item.name])) as Record<
      number,
      string
    >;
    const parents = [
      ...new Set(data.data.map(item => item.parent_id).filter((id): id is number => id !== null)),
    ].filter(id => !(id in known));
    setParentLookup({ source: data, names: known });
    if (parents.length) {
      const api = createCatalogAdminClient(session, () => permissions);
      void Promise.all(
        parents.map(async id => {
          try {
            const value = await api.category(id);
            return [id, value.name] as const;
          } catch {
            return [id, `Category #${id} (name unavailable)`] as const;
          }
        })
      ).then(found => {
        if (active) {
          setParentLookup({ source: data, names: { ...known, ...Object.fromEntries(found) } });
        }
      });
    }
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, session, rights, status]);
  /* eslint-enable react-hooks/set-state-in-effect */

  /* eslint-disable react-hooks/set-state-in-effect -- Start loading the category selected by the editor. */
  useEffect(() => {
    if (typeof editor !== 'number' || status !== 'authenticated') return;
    let active = true;
    setEditLoad('loading');
    setActionError('');
    void createCatalogAdminClient(session, () => permissions)
      .category(editor)
      .then(value => {
        if (active) {
          setForm({
            name: value.name,
            slug: value.slug,
            parent_id: value.parent_id == null ? '' : String(value.parent_id),
            description: value.description ?? '',
            image_url: value.image_url ?? '',
            sort_order: value.sort_order,
            is_active: value.is_active,
            is_featured: value.is_featured,
          });
          setEditLoad('idle');
        }
      })
      .catch(error => {
        if (active) {
          setActionError(catalogErrorMessage(error));
          setEditLoad('failed');
        }
      });
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editor, session, status, rights, editAttempt]);
  /* eslint-enable react-hooks/set-state-in-effect */

  function setField<K extends keyof CategoryForm>(key: K, value: CategoryForm[K]) {
    setForm(previous => ({ ...previous, [key]: value }));
  }
  const beginNew = () => {
    setForm({ ...emptyCategory });
    setEditLoad('idle');
    setActionError('');
    setEditor('create');
  };
  const beginEdit = (id: number) => {
    setEditLoad('loading');
    setActionError('');
    setEditor(id);
  };
  const closePanel = () => {
    if (saving) return;
    setEditor(null);
    setEditLoad('idle');
    setActionError('');
  };
  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (saving || !canWrite || editLoad !== 'idle' || editor === null) return;
    const api = createCatalogAdminClient(session, () => session.snapshot().permissions);
    await run(
      () => (editor === 'create' ? api.createCategory(form) : api.updateCategory(editor, form)),
      saved => {
        setFeedback(
          `Category “${saved.name}” ${editor === 'create' ? 'created' : 'updated'} successfully.`
        );
        setEditor(null);
        setForm({ ...emptyCategory });
        refresh();
      }
    );
  };

  const columns = useMemo<DataColumn<AdminCategory>[]>(() => {
    const parentNames = parentLookup?.source === data ? parentLookup.names : {};
    return [
      {
        key: 'category',
        title: 'Category',
        render: item => (
          <div className="ss-category-cell">
            <strong>{item.name}</strong>
            <span className="ss-category-slug">{item.slug}</span>
            {item.is_featured ? <span className="ss-category-featured">Featured</span> : null}
          </div>
        ),
      },
      {
        key: 'parent',
        title: 'Parent category',
        render: item =>
          item.parent_id === null ? (
            <span className="ss-category-subtle">Top level</span>
          ) : (
            <span>{parentNames[item.parent_id] ?? `Category #${item.parent_id} (resolving…)`}</span>
          ),
      },
      {
        key: 'status',
        title: 'Public status',
        render: item => (
          <StatusBadge
            label={item.is_active ? 'Active' : 'Inactive'}
            tone={item.is_active ? 'success' : 'neutral'}
          />
        ),
      },
      {
        key: 'sort',
        title: 'Display order',
        align: 'center',
        mobileHidden: true,
        render: item => <span className="ss-category-order">{item.sort_order}</span>,
      },
      ...(canWrite
        ? [
            {
              key: 'action',
              title: 'Actions',
              align: 'end' as const,
              render: (item: AdminCategory) => (
                <TableButton
                  type="button"
                  variant="secondary"
                  className="ss-table-edit"
                  onClick={() => beginEdit(item.id)}
                  aria-label={`Edit ${item.name}`}
                >
                  Edit
                </TableButton>
              ),
            },
          ]
        : []),
    ];
  }, [parentLookup, data, canWrite]);

  if (status !== 'authenticated') return null;
  if (!canRead) {
    return (
      <TableMessage
        kind="restricted"
        title="Category access unavailable"
        message="Your current staff permissions do not allow catalog category viewing."
      />
    );
  }
  const filtered =
    filters.q !== '' ||
    filters.status !== 'all' ||
    filters.sort_by !== 'sort_order' ||
    filters.parent_id !== '';
  return (
    <div className="ss-category-admin">
      <div className="ss-category-heading">
        <div>
          <span className="ss-manager-eyebrow">CATALOG MANAGEMENT</span>
          <h1>Categories</h1>
          <p>
            Organize the storefront taxonomy and control which categories are visible to customers.
          </p>
        </div>
        <div className="ss-category-heading-actions">
          <TableButton
            variant="secondary"
            type="button"
            disabled={loading}
            onClick={() => refresh()}
          >
            <ManagerIcon name="refresh" size={16} />
            Refresh
          </TableButton>
          {canWrite ? (
            <TableButton variant="primary" type="button" onClick={beginNew}>
              <ManagerIcon name="plus" size={16} />
              New category
            </TableButton>
          ) : null}
        </div>
      </div>
      {feedback ? <Notice tone="success">{feedback}</Notice> : null}
      <section className="ss-category-directory" aria-labelledby="ss-category-directory-title">
        <div className="ss-category-directory-heading">
          <div>
            <h2 id="ss-category-directory-title">Category directory</h2>
            <p>Search and manage your current category records</p>
          </div>
          <span className="ss-category-count" aria-live="polite">
            {data ? `${data.pagination.total_items.toLocaleString()} categories` : 'Live catalog'}
          </span>
        </div>
        <TableFilterBar
          onSubmit={apply}
          actions={
            <>
              <TableButton
                type="button"
                variant="ghost"
                onClick={clearFilters}
                disabled={
                  !filtered &&
                  !draft.q &&
                  !draft.parent_id &&
                  draft.status === 'all' &&
                  draft.sort_by === 'sort_order'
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
            id="categories-search"
            label="Search categories"
            value={draft.q}
            maxLength={100}
            placeholder="Name or keyword"
            onChange={event => setDraft(f => ({ ...f, q: event.target.value }))}
          />
          <div className="ss-field">
            <label className="form-label" htmlFor="categories-status">
              Visibility
            </label>
            <select
              id="categories-status"
              className="form-select"
              value={draft.status}
              onChange={event =>
                setDraft(f => ({ ...f, status: event.target.value as CatalogStatus }))
              }
            >
              <option value="all">All statuses</option>
              <option value="active">Active</option>
              <option value="inactive">Inactive</option>
            </select>
          </div>
          <div className="ss-field">
            <label className="form-label" htmlFor="categories-sort">
              Order by
            </label>
            <select
              id="categories-sort"
              className="form-select"
              value={draft.sort_by}
              onChange={event =>
                setDraft(f => ({ ...f, sort_by: event.target.value as CategorySort }))
              }
            >
              <option value="sort_order">Display order</option>
              <option value="name">Name</option>
              <option value="newest">Newest</option>
            </select>
          </div>
          <CategoryPicker
            id="categories-parent-filter"
            label="Parent category"
            value={draft.parent_id}
            onChange={value => setDraft(f => ({ ...f, parent_id: value }))}
            emptyLabel="Any parent"
          />
        </TableFilterBar>
        {filtered ? (
          <div className="ss-category-filter-applied" role="status">
            Filters applied to the server results{filters.q ? ` · Search: “${filters.q}”` : ''}.
          </div>
        ) : null}
        {loading ? (
          <TableMessage
            kind="loading"
            title="Loading categories"
            message="Fetching the current catalog from FastAPI…"
          />
        ) : loadError ? (
          <TableMessage kind="error" title="Categories could not be loaded" message={loadError}>
            <TableButton variant="secondary" type="button" onClick={() => refresh()}>
              Retry
            </TableButton>
          </TableMessage>
        ) : data?.data.length === 0 ? (
          <TableMessage
            title="No matching categories"
            message={
              filtered
                ? 'Try different search or filter settings.'
                : 'No category records are available yet.'
            }
          >
            {filtered ? (
              <TableButton variant="secondary" type="button" onClick={clearFilters}>
                Clear filters
              </TableButton>
            ) : canWrite ? (
              <TableButton variant="primary" type="button" onClick={beginNew}>
                Create category
              </TableButton>
            ) : null}
          </TableMessage>
        ) : data ? (
          <>
            <DataTable
              caption="Categories"
              rows={data.data}
              columns={columns}
              rowKey={category => category.id}
            />
            <TablePager
              label="Category"
              page={data.pagination.page}
              totalPages={data.pagination.total_pages}
              totalItems={data.pagination.total_items}
              hasPrevious={data.pagination.has_previous}
              hasNext={data.pagination.has_next}
              onPageChange={setPage}
            />
          </>
        ) : null}
      </section>
      <p className="ss-category-footnote">
        Changes are saved through FastAPI. Category slugs are permanent; parent hierarchy and
        activation restrictions are enforced by the server.
      </p>
      {canWrite && editor !== null ? (
        <FocusedDialog
          title={editor === 'create' ? 'Create category' : 'Edit category'}
          description={
            editor === 'create'
              ? 'Add a category to your catalog. You can change its public visibility later.'
              : 'Update category details. The permanent slug cannot be edited.'
          }
          busy={saving}
          onClose={closePanel}
        >
          {actionError ? <Notice tone="danger">{actionError}</Notice> : null}
          {editLoad === 'loading' ? (
            <TableMessage
              kind="loading"
              title="Loading category details"
              message="Fetching the latest details from FastAPI…"
            />
          ) : editLoad === 'failed' ? (
            <TableMessage
              kind="error"
              title="Category details unavailable"
              message="The edit form cannot be used until the current category details are loaded."
            >
              <TableButton
                type="button"
                variant="secondary"
                onClick={() => {
                  setEditLoad('loading');
                  setEditAttempt(n => n + 1);
                }}
              >
                Retry loading
              </TableButton>
            </TableMessage>
          ) : (
            <form className="ss-category-form" onSubmit={event => void save(event)}>
              <div className="ss-category-form-grid">
                <FormField
                  id="category-name"
                  label="Category name"
                  value={form.name}
                  required
                  maxLength={120}
                  onChange={event => setField('name', event.target.value)}
                />
                <FormField
                  id="category-slug"
                  label={editor === 'create' ? 'URL slug' : 'URL slug (permanent)'}
                  value={form.slug ?? ''}
                  required={editor === 'create'}
                  disabled={typeof editor === 'number'}
                  pattern="[a-z0-9]+(-[a-z0-9]+)*"
                  maxLength={140}
                  placeholder="example-category"
                  hint="Lowercase letters, numbers, and hyphens only."
                  onChange={event => setField('slug', event.target.value)}
                />
                <div className="ss-category-full">
                  <CategoryPicker
                    id="category-parent"
                    label="Parent category"
                    value={String(form.parent_id ?? '')}
                    onChange={value => setField('parent_id', value)}
                    emptyLabel="No parent (top-level)"
                    excludeId={typeof editor === 'number' ? editor : null}
                  />
                </div>
                <FormField
                  id="category-sort-order"
                  label="Display sort order"
                  type="number"
                  step={1}
                  required
                  value={form.sort_order}
                  onChange={event => setField('sort_order', event.target.value)}
                />
                <div className="ss-category-full">
                  <TextareaField
                    id="category-description"
                    label="Description"
                    rows={3}
                    maxLength={4000}
                    value={form.description ?? ''}
                    onChange={event => setField('description', event.target.value)}
                  />
                </div>
                <div className="ss-category-full">
                  <FormField
                    id="category-image-url"
                    label="Category image path (optional)"
                    placeholder="/media/categories/example.jpg"
                    value={form.image_url ?? ''}
                    maxLength={2048}
                    hint="Only first-party /media/ paths are accepted by FastAPI."
                    onChange={event => setField('image_url', event.target.value)}
                  />
                </div>
              </div>
              <div className="ss-category-switches">
                <label>
                  <input
                    type="checkbox"
                    checked={form.is_featured}
                    onChange={event => setField('is_featured', event.target.checked)}
                  />
                  <span>
                    <strong>Featured category</strong>
                    <small>Highlight in sections that support featured categories</small>
                  </span>
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={form.is_active}
                    onChange={event => setField('is_active', event.target.checked)}
                  />
                  <span>
                    <strong>Active for customers</strong>
                    <small>Visibility is still subject to server rules and parent state</small>
                  </span>
                </label>
              </div>
              <div className="ss-dialog-actions">
                <TableButton
                  variant="secondary"
                  type="button"
                  onClick={closePanel}
                  disabled={saving}
                >
                  Cancel
                </TableButton>
                <TableButton variant="primary" type="submit" disabled={saving}>
                  {saving ? 'Saving…' : editor === 'create' ? 'Create category' : 'Save changes'}
                </TableButton>
              </div>
            </form>
          )}
        </FocusedDialog>
      ) : null}
    </div>
  );
}
