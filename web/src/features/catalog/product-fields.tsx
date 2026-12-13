'use client';
import { FormField, TextareaField } from '@/components/forms';
import type { ProductForm } from './catalog-admin-client.ts';
import { CategoryPicker } from './category-picker';

/** Shared product fields. FastAPI owns publication and validates category ancestry. */
export function ProductFields({
  form,
  onChange,
  editing = false,
  disabled = false,
}: {
  form: ProductForm;
  onChange: (next: ProductForm) => void;
  editing?: boolean;
  disabled?: boolean;
}) {
  const set = <K extends keyof ProductForm>(key: K, value: ProductForm[K]) =>
    onChange({ ...form, [key]: value });
  return (
    <div className="ss-product-fields">
      <fieldset className="ss-product-fieldset" disabled={disabled}>
        <legend>Product identity</legend>
        <p className="ss-product-fieldset-hint">
          The name, permanent URL and catalog placement customers will see.
        </p>
        <div className="ss-product-fields-grid">
          <FormField
            id="product-name"
            label="Product name"
            required
            maxLength={180}
            value={form.name}
            placeholder="Product name"
            disabled={disabled}
            onChange={e => set('name', e.target.value)}
          />
          <FormField
            id="product-slug"
            label={editing ? 'URL slug (cannot be changed)' : 'URL slug'}
            required={!editing}
            maxLength={200}
            pattern="[a-z0-9]+(-[a-z0-9]+)*"
            value={form.slug ?? ''}
            disabled={disabled || editing}
            hint={
              editing
                ? 'Existing links keep this permanent slug.'
                : 'Lowercase letters, numbers and hyphens only.'
            }
            placeholder="product-url-slug"
            onChange={e => set('slug', e.target.value)}
          />
          <CategoryPicker
            id="product-category"
            label="Catalog category"
            value={String(form.category_id ?? '')}
            onChange={value => set('category_id', value)}
            emptyLabel="No category selected"
            disabled={disabled}
          />
          <FormField
            id="product-brand"
            label="Brand (optional)"
            value={form.brand ?? ''}
            maxLength={120}
            disabled={disabled}
            placeholder="Brand name"
            onChange={e => set('brand', e.target.value)}
          />
        </div>
      </fieldset>
      <fieldset className="ss-product-fieldset" disabled={disabled}>
        <legend>Customer-facing details</legend>
        <p className="ss-product-fieldset-hint">
          Use plain language so customers can understand product contents and storage requirements.
        </p>
        <div className="ss-product-fields-grid">
          <div className="ss-product-fields-span">
            <TextareaField
              id="product-description"
              label="Description"
              rows={4}
              maxLength={12000}
              disabled={disabled}
              value={form.description ?? ''}
              onChange={e => set('description', e.target.value)}
            />
          </div>
          <div>
            <TextareaField
              id="product-ingredients"
              label="Ingredients (optional)"
              rows={3}
              maxLength={12000}
              disabled={disabled}
              value={form.ingredients ?? ''}
              onChange={e => set('ingredients', e.target.value)}
            />
          </div>
          <div>
            <TextareaField
              id="product-allergen_information"
              label="Allergen information (optional)"
              rows={3}
              maxLength={12000}
              disabled={disabled}
              value={form.allergen_information ?? ''}
              onChange={e => set('allergen_information', e.target.value)}
            />
          </div>
          <div className="ss-product-fields-span">
            <TextareaField
              id="product-storage_instructions"
              label="Storage instructions (optional)"
              rows={2}
              maxLength={12000}
              disabled={disabled}
              value={form.storage_instructions ?? ''}
              onChange={e => set('storage_instructions', e.target.value)}
            />
          </div>
        </div>
      </fieldset>
      <fieldset className="ss-product-fieldset" disabled={disabled}>
        <legend>Catalog flags</legend>
        <div className="ss-product-checklist">
          <label>
            <input
              type="checkbox"
              checked={form.is_featured}
              disabled={disabled}
              onChange={e => set('is_featured', e.target.checked)}
            />
            <span>
              <strong>Featured product</strong>
              <small>Eligible for featured catalog placement where supported.</small>
            </span>
          </label>
          <label>
            <input
              type="checkbox"
              checked={form.is_perishable}
              disabled={disabled}
              onChange={e => set('is_perishable', e.target.checked)}
            />
            <span>
              <strong>Perishable</strong>
              <small>This product needs special handling.</small>
            </span>
          </label>
          <label>
            <input
              type="checkbox"
              checked={form.requires_expiry_tracking}
              disabled={disabled}
              onChange={e => set('requires_expiry_tracking', e.target.checked)}
            />
            <span>
              <strong>Track expiry dates</strong>
              <small>Require expiry information for relevant inventory workflows.</small>
            </span>
          </label>
        </div>
      </fieldset>
    </div>
  );
}
