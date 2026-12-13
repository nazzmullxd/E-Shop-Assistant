'use client';
import type { Dispatch, SetStateAction, FormEvent } from 'react';
import type { Address, AddressDraft, Serviceability } from '@/features/checkout/checkout-client.ts';
const contactFields = [
  {
    key: 'recipient_name',
    label: 'Recipient name',
    max: 150,
    required: true,
    autoComplete: 'name',
  },
  {
    key: 'phone',
    label: 'Phone number',
    max: 30,
    required: true,
    type: 'tel',
    autoComplete: 'tel',
  },
] as const;
const locationFields = [
  {
    key: 'address_line1',
    label: 'Address line 1',
    max: 255,
    required: true,
    autoComplete: 'address-line1',
  },
  { key: 'address_line2', label: 'Address line 2', max: 255, autoComplete: 'address-line2' },
  { key: 'area', label: 'Area / neighbourhood', max: 120, autoComplete: 'address-level3' },
  { key: 'city', label: 'City', max: 100, required: true, autoComplete: 'address-level2' },
  { key: 'postal_code', label: 'Postal code', max: 20, autoComplete: 'postal-code' },
] as const;
export type AddressForm = {
  label: string;
  recipient_name: string;
  phone: string;
  address_line1: string;
  address_line2: string;
  area: string;
  city: string;
  postal_code: string;
  delivery_instructions: string;
  is_default: boolean;
};
export const emptyForm = (): AddressForm => ({
  label: '',
  recipient_name: '',
  phone: '',
  address_line1: '',
  address_line2: '',
  area: '',
  city: '',
  postal_code: '',
  delivery_instructions: '',
  is_default: false,
});
export const formFrom = (item: Address): AddressForm => ({
  label: item.label || '',
  recipient_name: item.recipient_name,
  phone: item.phone,
  address_line1: item.address_line1,
  address_line2: item.address_line2 || '',
  area: item.area || '',
  city: item.city,
  postal_code: item.postal_code || '',
  delivery_instructions: item.delivery_instructions || '',
  is_default: item.is_default,
});
export const payloadFrom = (draft: AddressForm, create: boolean): AddressDraft => ({
  label: draft.label,
  recipient_name: draft.recipient_name,
  phone: draft.phone,
  address_line1: draft.address_line1,
  address_line2: draft.address_line2,
  area: draft.area,
  city: draft.city,
  postal_code: draft.postal_code,
  delivery_instructions: draft.delivery_instructions,
  ...(create ? { is_default: draft.is_default } : {}),
});
export function Coverage({ value }: { value: Serviceability }) {
  return (
    <div
      className={`ss-address-coverage ${value.serviceable ? 'is-available' : 'is-unavailable'}`}
      role="status"
    >
      <span className="ss-address-coverage-mark" aria-hidden="true">
        {value.serviceable ? '✓' : '!'}
      </span>
      <span>
        <strong>
          {value.serviceable ? 'Delivery coverage available' : 'Outside current delivery coverage'}
        </strong>
        <small>
          {value.serviceable
            ? value.delivery_zone?.name
              ? `Delivery zone: ${value.delivery_zone.name}`
              : 'This location is within an active delivery zone.'
            : value.reason || 'This location is not within an active delivery zone.'}
        </small>
      </span>
    </div>
  );
}

export function AddressEditorFields({
  draft,
  setDraft,
  editId,
  pending,
  formError,
  setFormError,
  draftCoverage,
  setDraftCoverage,
  onSubmit,
  onCheck,
  onClose,
}: {
  draft: AddressForm;
  setDraft: Dispatch<SetStateAction<AddressForm>>;
  editId: number | null;
  pending: string;
  formError: string;
  setFormError: (value: string) => void;
  draftCoverage: Serviceability | null;
  setDraftCoverage: (value: Serviceability | null) => void;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  onCheck: () => void;
  onClose: () => void;
}) {
  const field = (item: (typeof contactFields)[number] | (typeof locationFields)[number]) => {
    const key = item.key as keyof AddressForm;
    return (
      <label className="ss-address-field" key={item.key} htmlFor={`address-${item.key}`}>
        <span>
          {item.label}
          {'required' in item && item.required ? <em aria-hidden="true"> *</em> : null}
        </span>
        <input
          id={`address-${item.key}`}
          name={item.key}
          type={'type' in item ? item.type : 'text'}
          autoComplete={item.autoComplete}
          maxLength={item.max}
          required={'required' in item && item.required}
          aria-required={'required' in item && item.required ? true : undefined}
          disabled={Boolean(pending)}
          value={draft[key] as string}
          onChange={event => {
            setDraft(current => ({ ...current, [key]: event.target.value }));
            setDraftCoverage(null);
            setFormError('');
          }}
        />
      </label>
    );
  };

  return (
    <form className="ss-address-form" onSubmit={onSubmit}>
      {formError ? (
        <div className="ss-address-form-error" role="alert">
          {formError}
        </div>
      ) : null}
      <label className="ss-address-field ss-address-label-field" htmlFor="address-label">
        <span>
          Address label <small>Optional</small>
        </span>
        <input
          id="address-label"
          name="label"
          autoComplete="off"
          maxLength={60}
          disabled={Boolean(pending)}
          value={draft.label}
          placeholder="e.g. Home, Office or Warehouse"
          onChange={event => setDraft(current => ({ ...current, label: event.target.value }))}
        />
      </label>
      <section className="ss-address-form-section">
        <div>
          <h3>Recipient and contact</h3>
          <p>Who should receive this delivery?</p>
        </div>
        <div className="ss-address-form-grid">{contactFields.map(field)}</div>
      </section>
      <section className="ss-address-form-section">
        <div>
          <h3>Delivery location</h3>
          <p>Provide the full address. Required fields are marked with an asterisk.</p>
        </div>
        <div className="ss-address-form-grid">{locationFields.map(field)}</div>
      </section>
      <label className="ss-address-field" htmlFor="address-delivery-instructions">
        <span>
          Delivery instructions <small>Optional</small>
        </span>
        <textarea
          id="address-delivery-instructions"
          name="delivery_instructions"
          rows={3}
          maxLength={1000}
          disabled={Boolean(pending)}
          value={draft.delivery_instructions}
          placeholder="Landmark, floor, gate or other helpful details"
          onChange={event =>
            setDraft(current => ({ ...current, delivery_instructions: event.target.value }))
          }
        />
      </label>
      {editId === null ? (
        <label className="ss-address-default-check">
          <input
            type="checkbox"
            checked={draft.is_default}
            disabled={Boolean(pending)}
            onChange={event =>
              setDraft(current => ({ ...current, is_default: event.target.checked }))
            }
          />
          <span>
            <strong>Set as my default address</strong>
            <small>
              Use this address as the preferred delivery address where the checkout flow supports
              it.
            </small>
          </span>
        </label>
      ) : null}
      <div className="ss-address-form-coverage">
        <div>
          <strong>Check delivery coverage</strong>
          <p>
            Coverage is based on city, area and postal code. It does not prevent saving an address.
          </p>
        </div>
        <button
          type="button"
          className="ss-address-action-secondary"
          onClick={onCheck}
          disabled={Boolean(pending) || !draft.city.trim()}
        >
          {pending === 'draft-coverage' ? 'Checking…' : 'Check coverage'}
        </button>
      </div>
      {draftCoverage ? <Coverage value={draftCoverage} /> : null}
      <div className="ss-dialog-actions ss-address-form-actions">
        <button
          type="button"
          className="ss-address-action-secondary"
          onClick={onClose}
          disabled={Boolean(pending)}
        >
          Cancel
        </button>
        <button type="submit" className="ss-address-action-primary" disabled={Boolean(pending)}>
          {pending === 'save' ? 'Saving…' : editId === null ? 'Save address' : 'Save changes'}
        </button>
      </div>
    </form>
  );
}
