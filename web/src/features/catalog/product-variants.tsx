'use client';
import { useMutation } from '@/lib/use-mutation';
import { useResource } from '@/lib/use-resource';
import { resourceScope } from '@/lib/resource-state.ts';
import { TableButton } from '@/components/table-button';

import { useCallback, useState, type FormEvent } from 'react';
import Link from 'next/link';
import { useManagerAuth } from '@/features/auth/manager-auth-provider';
import { canManage } from '@/features/workspace/workspace-access.ts';
import { INVENTORY_PERMISSIONS } from '@/features/inventory/inventory-client.ts';
import {
  createCatalogMediaClient,
  MEDIA_PERMISSIONS,
  VARIANT_UNITS,
  PACKAGE_UNITS,
  type VariantRecord,
  type VariantForm,
  catalogErrorMessage,
} from './catalog-admin-client.ts';
import { FormField, SelectField } from '@/components/forms';
import { Notice } from '@/components/states';
import { DataTable, TableMessage, StatusBadge, type DataColumn } from '@/components/admin-table';
import { FocusedDialog } from '@/components/focused-dialog';
import { ManagerIcon } from '@/features/workspace/manager-icons';

const empty = (): VariantForm => ({
  sku: '',
  barcode: '',
  variant_name: '',
  unit_code: 'piece',
  package_content_quantity: '',
  package_content_unit_code: '',
  price: '',
  compare_at_price: '',
  reorder_level: '0',
  allow_fractional_quantity: false,
  is_default: false,
  is_active: true,
});
const fromRecord = (v: VariantRecord): VariantForm => ({
  sku: v.sku ?? '',
  barcode: v.barcode ?? '',
  variant_name: v.variant_name,
  unit_code: v.unit_code,
  package_content_quantity: v.package_content_quantity ?? '',
  package_content_unit_code: v.package_content_unit_code ?? '',
  price: String(v.price),
  compare_at_price: v.compare_at_price ?? '',
  reorder_level: String(v.reorder_level),
  allow_fractional_quantity: v.allow_fractional_quantity,
  is_default: v.is_default,
  is_active: v.is_active,
});
function VariantFields({
  value,
  onChange,
  disabled,
}: {
  value: VariantForm;
  onChange: (v: VariantForm) => void;
  disabled: boolean;
}) {
  const put = <K extends keyof VariantForm>(field: K, next: VariantForm[K]) =>
    onChange({ ...value, [field]: next });
  return (
    <div className="ss-product-fields">
      <fieldset className="ss-product-fieldset" disabled={disabled}>
        <legend>Identification & unit</legend>
        <div className="ss-product-fields-grid">
          <FormField
            id="variant-name"
            label="Variant name"
            required
            maxLength={150}
            value={value.variant_name}
            onChange={e => put('variant_name', e.target.value)}
            disabled={disabled}
            placeholder="Variant description"
          />
          <FormField
            id="variant-sku"
            label="SKU"
            required
            maxLength={80}
            value={value.sku}
            onChange={e => put('sku', e.target.value)}
            disabled={disabled}
          />
          <FormField
            id="variant-barcode"
            label="Barcode (optional)"
            maxLength={80}
            value={value.barcode ?? ''}
            onChange={e => put('barcode', e.target.value)}
            disabled={disabled}
          />
          <SelectField
            id="variant-unit"
            label="Sale unit"
            value={value.unit_code}
            onChange={e => put('unit_code', e.target.value)}
            disabled={disabled}
          >
            {VARIANT_UNITS.map(unit => (
              <option value={unit} key={unit}>
                {unit}
              </option>
            ))}
          </SelectField>
          <FormField
            id="variant-package-quantity"
            label="Package content quantity (optional)"
            type="number"
            min="0.001"
            step="0.001"
            value={value.package_content_quantity ?? ''}
            onChange={e => put('package_content_quantity', e.target.value)}
            disabled={disabled}
          />
          <SelectField
            id="variant-package-unit"
            label="Package content unit"
            value={value.package_content_unit_code ?? ''}
            onChange={e => put('package_content_unit_code', e.target.value)}
            disabled={disabled}
          >
            <option value="">Not applicable</option>
            {PACKAGE_UNITS.map(unit => (
              <option key={unit} value={unit}>
                {unit}
              </option>
            ))}
          </SelectField>
        </div>
      </fieldset>
      <fieldset className="ss-product-fieldset" disabled={disabled}>
        <legend>Pricing & stock guidance</legend>
        <div className="ss-product-fields-grid">
          <FormField
            id="variant-price"
            label="Sale price (৳)"
            required
            type="number"
            min="0"
            step="0.01"
            value={value.price}
            onChange={e => put('price', e.target.value)}
            disabled={disabled}
          />
          <FormField
            id="variant-compare"
            label="Compare-at price (৳, optional)"
            type="number"
            min="0"
            step="0.01"
            value={value.compare_at_price ?? ''}
            onChange={e => put('compare_at_price', e.target.value)}
            disabled={disabled}
          />
          <FormField
            id="variant-reorder"
            label="Reorder level"
            required
            type="number"
            min="0"
            step="0.001"
            value={value.reorder_level}
            onChange={e => put('reorder_level', e.target.value)}
            disabled={disabled}
          />
        </div>
        <p className="ss-product-fieldset-hint">
          FastAPI validates prices, identifiers, package units and inventory constraints.
        </p>
      </fieldset>
      <fieldset className="ss-product-fieldset" disabled={disabled}>
        <legend>Availability options</legend>
        <div className="ss-product-checklist">
          <label>
            <input
              type="checkbox"
              checked={value.is_active}
              disabled={disabled}
              onChange={e => put('is_active', e.target.checked)}
            />
            <span>
              <strong>Active variant</strong>
              <small>Controls whether the variant is enabled for catalog use.</small>
            </span>
          </label>
          <label>
            <input
              type="checkbox"
              checked={value.is_default}
              disabled={disabled}
              onChange={e => put('is_default', e.target.checked)}
            />
            <span>
              <strong>Default variant</strong>
              <small>Only one variant can be default; the server enforces the rule.</small>
            </span>
          </label>
          <label>
            <input
              type="checkbox"
              checked={value.allow_fractional_quantity}
              disabled={disabled}
              onChange={e => put('allow_fractional_quantity', e.target.checked)}
            />
            <span>
              <strong>Allow fractional sale quantity</strong>
              <small>Available only for supported weight/volume units.</small>
            </span>
          </label>
        </div>
      </fieldset>
    </div>
  );
}
export function ProductVariants({
  productId,
  onChanged,
  onBusyChange,
}: {
  productId: number;
  onChanged: () => void;
  onBusyChange: (busy: boolean) => void;
}) {
  const { session, user, permissions, status } = useManagerAuth();
  const rights = permissions.join('|');
  const canWrite = canManage(user, permissions, MEDIA_PERMISSIONS.variants);
  const canViewStock = canManage(user, permissions, INVENTORY_PERMISSIONS.read);
  const scope = resourceScope(user?.id, rights, status, productId);
  const load = useCallback(
    () =>
      createCatalogMediaClient(session, () => session.snapshot().permissions).variants(productId),
    [session, productId]
  );
  const {
    data,
    loading,
    error: loadError,
    refresh: reload,
  } = useResource({
    scope,
    enabled: status === 'authenticated' && canManage(user, permissions, MEDIA_PERMISSIONS.read),
    load,
    describeError: catalogErrorMessage,
    retain: false,
  });
  const items = data ?? [];
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [editor, setEditor] = useState<'create' | number | null>(null);
  const [form, setForm] = useState<VariantForm>(empty);

  const { busy, run } = useMutation(scope, {
    onError: err => setError(catalogErrorMessage(err)),
    onStart: () => {
      setError('');
      setMessage('');
    },
    onBusyChange,
  });
  function choose(record: VariantRecord | null) {
    setForm(
      record ? fromRecord(record) : { ...empty(), is_default: !items.some(x => x.is_default) }
    );
    setError('');
    setEditor(record?.id ?? 'create');
  }
  function close() {
    if (!busy) {
      setEditor(null);
      setError('');
    }
  }
  function refresh() {
    setError('');
    reload();
  }
  async function save(e: FormEvent) {
    e.preventDefault();
    if (busy || !canWrite || editor === null) return;
    const api = createCatalogMediaClient(session, () => session.snapshot().permissions);
    await run(
      () =>
        editor === 'create'
          ? api.createVariant(productId, form)
          : api.updateVariant(productId, editor, form),
      () => {
        setMessage(editor === 'create' ? 'Variant created.' : 'Variant updated.');
        setEditor(null);
        setForm(empty());
        reload();
        onChanged();
      }
    );
  }
  const columns: DataColumn<VariantRecord>[] = [
    {
      key: 'variant',
      title: 'Variant',
      render: item => (
        <div className="ss-product-name-cell">
          <strong>{item.variant_name}</strong>
          {item.is_default ? (
            <span className="ss-product-default-note">Default variant</span>
          ) : null}
        </div>
      ),
    },
    {
      key: 'identifiers',
      title: 'SKU / barcode',
      render: item => (
        <div className="ss-product-name-cell">
          <span>{item.sku ?? '—'}</span>
          {item.barcode ? <small>{item.barcode}</small> : null}
        </div>
      ),
    },
    { key: 'unit', title: 'Unit', render: item => <span>{item.unit_code}</span> },
    {
      key: 'price',
      title: 'Price',
      render: item => <strong className="ss-product-price">৳{item.price}</strong>,
    },
    {
      key: 'status',
      title: 'Status',
      render: item => (
        <StatusBadge
          label={item.is_active ? 'Active' : 'Inactive'}
          tone={item.is_active ? 'success' : 'neutral'}
        />
      ),
    },
    {
      key: 'action',
      title: 'Actions',
      align: 'end',
      render: item => (
        <div className="ss-product-inline-actions">
          {canWrite ? (
            <TableButton
              type="button"
              variant="secondary"
              disabled={busy}
              onClick={() => choose(item)}
            >
              Edit
            </TableButton>
          ) : null}
          {canViewStock ? (
            <Link
              className="ss-table-button ss-table-button-ghost"
              href={`/manager/inventory?variant_id=${item.id}`}
            >
              Inventory
            </Link>
          ) : null}
          {!canWrite && !canViewStock ? <span>Read only</span> : null}
        </div>
      ),
    },
  ];
  return (
    <section className="ss-product-panel" aria-label="Product variants">
      <div className="ss-product-surface-heading ss-product-section-head">
        <div>
          <h2>Variants</h2>
          <p>
            Manage sale units, identifiers, pricing and availability. No variant deletion is
            supported.
          </p>
        </div>
        <div className="ss-product-head-actions">
          <TableButton
            type="button"
            variant="secondary"
            disabled={busy || loading}
            onClick={refresh}
          >
            <ManagerIcon name="refresh" size={16} />
            Refresh
          </TableButton>
          {canWrite ? (
            <TableButton
              type="button"
              variant="primary"
              disabled={busy}
              onClick={() => choose(null)}
            >
              <ManagerIcon name="plus" size={16} />
              Add variant
            </TableButton>
          ) : null}
        </div>
      </div>
      {message ? <Notice tone="success">{message}</Notice> : null}
      {loading ? (
        <TableMessage
          title="Loading variants"
          message="Fetching the product's current variants…"
          kind="loading"
        />
      ) : loadError ? (
        <TableMessage title="Unable to load variants" message={loadError} kind="error">
          <TableButton type="button" variant="secondary" onClick={refresh}>
            Retry
          </TableButton>
        </TableMessage>
      ) : (
        <DataTable
          caption="Product variants"
          variant="operational"
          rows={items}
          rowKey={item => item.id}
          columns={columns}
          emptyLabel="No variants added. Use Add variant if your role allows editing."
        />
      )}
      {!canWrite ? (
        <p className="ss-product-permission-note">
          Variant editing requires catalog.variants.manage permission.
        </p>
      ) : null}
      {editor !== null && canWrite ? (
        <FocusedDialog
          title={editor === 'create' ? 'Add product variant' : `Edit variant #${editor}`}
          description="Changes are verified by FastAPI, including SKU uniqueness and default-variant rules."
          busy={busy}
          onClose={close}
        >
          <form className="ss-product-edit-form" onSubmit={e => void save(e)}>
            {error ? <Notice tone="danger">{error}</Notice> : null}
            <VariantFields value={form} onChange={setForm} disabled={busy} />
            <div className="ss-dialog-actions">
              <TableButton variant="secondary" type="button" disabled={busy} onClick={close}>
                Cancel
              </TableButton>
              <TableButton variant="primary" disabled={busy} type="submit">
                {busy ? 'Saving…' : editor === 'create' ? 'Create variant' : 'Save variant'}
              </TableButton>
            </div>
          </form>
        </FocusedDialog>
      ) : null}
    </section>
  );
}
