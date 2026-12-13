'use client';

import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { useCustomerAuth } from '@/features/auth/auth-provider';
import {
  createCheckoutClient,
  type Address,
  type Serviceability,
} from '@/features/checkout/checkout-client.ts';
import { ConfirmationDialog, FocusedDialog } from '@/components/focused-dialog';
import {
  AddressEditorFields,
  Coverage,
  emptyForm,
  formFrom,
  payloadFrom,
} from './address-editor-fields';
import type { AddressForm } from './address-editor-fields';
import { CustomerAccountNav } from './customer-account-nav';

type ConfirmAction = { kind: 'delete' | 'default'; address: Address } | null;
function errorText(error: unknown) {
  return error instanceof Error ? error.message : 'The address request failed.';
}
function addressLines(address: Address) {
  return [
    address.address_line1,
    address.address_line2,
    address.area,
    address.city,
    address.postal_code,
  ]
    .filter(Boolean)
    .join(', ');
}

export function AddressesPanel() {
  const { session } = useCustomerAuth();
  const router = useRouter();
  const params = useSearchParams();
  const editParam = params.get('edit');
  const requestedEdit = Number(editParam);
  const client = useMemo(() => createCheckoutClient(session.request), [session]);
  const [addresses, setAddresses] = useState<Address[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [pending, setPending] = useState('');
  const busy = useRef(false);
  const mounted = useRef(false);
  const [editor, setEditor] = useState<{ id: number | null } | null>(null);
  const editId = editor?.id ?? null;
  const [draft, setDraft] = useState<AddressForm>(emptyForm);
  const [formError, setFormError] = useState('');
  const [coverage, setCoverage] = useState<Record<number, Serviceability>>({});
  const [draftCoverage, setDraftCoverage] = useState<Serviceability | null>(null);
  const [confirmAction, setConfirmAction] = useState<ConfirmAction>(null);
  const requestVersion = useRef(0);
  const initializedEdit = useRef<number | null>(null);

  const closeEditor = useCallback(() => {
    initializedEdit.current = null;
    requestVersion.current += 1;
    setLoading(false);
    setEditor(null);
    setDraft(emptyForm());
    setDraftCoverage(null);
    setFormError('');
    router.replace('/addresses', { scroll: false });
  }, [router]);

  const load = useCallback(
    async (syncEdit = true, quiet = false) => {
      const version = ++requestVersion.current;
      if (!quiet) setLoading(true);
      setError('');
      try {
        const rows = await client.listAddresses();
        if (!mounted.current || version !== requestVersion.current) return;
        setAddresses(rows);
        if (syncEdit && editParam !== null) {
          // Only records returned by the authenticated customer's own list can be opened for editing.
          const address =
            Number.isSafeInteger(requestedEdit) && requestedEdit > 0
              ? rows.find(item => item.id === requestedEdit)
              : undefined;
          if (address) {
            if (initializedEdit.current !== address.id) {
              initializedEdit.current = address.id;
              setEditor({ id: address.id });
              setDraft(formFrom(address));
            }
          } else {
            router.replace('/addresses', { scroll: false });
          }
        }
      } catch (requestError) {
        if (mounted.current && version === requestVersion.current) {
          setError(errorText(requestError));
        }
      } finally {
        if (mounted.current && version === requestVersion.current && !quiet) setLoading(false);
      }
    },
    [client, editParam, requestedEdit, router]
  );

  /* eslint-disable react-hooks/set-state-in-effect -- Start the scoped address request and invalidate it on cleanup. */
  useEffect(() => {
    mounted.current = true;
    void load();
    return () => {
      mounted.current = false;
      requestVersion.current += 1;
    };
  }, [load]);
  /* eslint-enable react-hooks/set-state-in-effect */

  const openCreate = () => {
    initializedEdit.current = null;
    requestVersion.current += 1;
    setLoading(false);
    setEditor({ id: null });
    setDraft(emptyForm());
    setDraftCoverage(null);
    setFormError('');
    router.replace('/addresses', { scroll: false });
  };
  const selectEdit = (address: Address) => {
    initializedEdit.current = address.id;
    setEditor({ id: address.id });
    setDraft(formFrom(address));
    setDraftCoverage(null);
    setFormError('');
    router.replace(`/addresses?edit=${address.id}`, { scroll: false });
  };
  const run = async (
    label: string,
    work: () => Promise<unknown>,
    success?: string,
    inlineError = false
  ) => {
    if (busy.current) return false;
    busy.current = true;
    setPending(label);
    if (!inlineError || success) setError('');
    if (success) setNotice('');
    if (inlineError) setFormError('');
    try {
      await work();
      if (mounted.current && success) {
        setNotice(success);
        setCoverage({});
        await load(false, true);
      }
      return true;
    } catch (requestError) {
      if (mounted.current) {
        if (inlineError) setFormError(errorText(requestError));
        else setError(errorText(requestError));
      }
      return false;
    } finally {
      busy.current = false;
      if (mounted.current) setPending('');
    }
  };
  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy.current) return;
    const creating = editId === null;
    const payload = payloadFrom(draft, creating);
    const succeeded = await run(
      'save',
      async () => {
        if (creating) await client.createAddress(payload);
        else await client.updateAddress(editId!, payload);
      },
      creating ? 'Delivery address added.' : 'Delivery address updated.',
      true
    );
    if (succeeded && mounted.current) closeEditor();
  };
  const confirm = async () => {
    if (!confirmAction) return;
    const action = confirmAction;
    const succeeded = await run(
      `${action.kind}-${action.address.id}`,
      async () => {
        if (action.kind === 'delete') await client.deleteAddress(action.address.id);
        else await client.makeDefault(action.address.id);
      },
      action.kind === 'delete' ? 'Delivery address removed.' : 'Default address updated.'
    );
    if (succeeded && mounted.current && action.kind === 'delete' && editId === action.address.id) {
      closeEditor();
    }
    // Close the confirmation on failure too, so the page-level API error is visible and announced.
    if (mounted.current) setConfirmAction(null);
  };
  const checkSaved = (address: Address) =>
    run(`coverage-${address.id}`, async () => {
      const result = await client.checkSaved(address.id);
      if (mounted.current) setCoverage(existing => ({ ...existing, [address.id]: result }));
    });
  const checkDraft = () =>
    run(
      'draft-coverage',
      async () => {
        setDraftCoverage(null);
        const result = await client.checkDraft({
          city: draft.city,
          area: draft.area,
          postal_code: draft.postal_code,
        });
        if (mounted.current) setDraftCoverage(result);
      },
      undefined,
      true
    );

  return (
    <div className="ss-account-page ss-addresses-page">
      <div className="ss-account-width">
        <header className="ss-account-heading">
          <div>
            <span className="ss-account-eyebrow">Customer account</span>
            <h1>Saved addresses</h1>
            <p>Manage delivery details and check whether an address is covered before checkout.</p>
          </div>
          <div className="ss-account-heading-actions">
            <Link className="ss-account-secondary" href="/checkout">
              Go to checkout <span aria-hidden="true">→</span>
            </Link>
            {!loading && !error && addresses.length > 0 ? (
              <button
                type="button"
                className="ss-account-primary"
                onClick={openCreate}
                disabled={Boolean(pending)}
              >
                ＋ Add address
              </button>
            ) : null}
          </div>
        </header>
        <CustomerAccountNav active="addresses" />
        {error ? (
          <div className="ss-account-message is-error" role="alert">
            <span>{error}</span>
            <button type="button" onClick={() => void load(false)} disabled={Boolean(pending)}>
              Reload addresses
            </button>
          </div>
        ) : null}
        {notice ? (
          <div className="ss-account-message is-success" role="status">
            {notice}
          </div>
        ) : null}
        <div className="ss-address-workspace">
          <section className="ss-address-main" aria-labelledby="ss-address-list-title">
            <div className="ss-address-section-heading">
              <div>
                <span className="ss-address-overline">Your delivery details</span>
                <h2 id="ss-address-list-title">
                  Address book <span>{loading ? '…' : addresses.length}</span>
                </h2>
                <p>Keep your delivery contacts up to date for faster checkout.</p>
              </div>
            </div>
            {loading ? (
              <div
                className="ss-address-card-grid"
                aria-busy="true"
                aria-label="Loading saved addresses"
              >
                {[1, 2].map(item => (
                  <div className="ss-address-skeleton" key={item}>
                    <i />
                    <i />
                    <i />
                    <i />
                  </div>
                ))}
              </div>
            ) : null}
            {!loading && !error && addresses.length === 0 ? (
              <div className="ss-address-empty">
                <span className="ss-address-empty-icon" aria-hidden="true">
                  ⌖
                </span>
                <h3>No saved addresses yet</h3>
                <p>
                  Add a delivery address so you can select it during checkout. You can save an
                  address even if coverage has not been checked.
                </p>
                <button type="button" className="ss-account-primary" onClick={openCreate}>
                  Add your first address
                </button>
              </div>
            ) : null}
            {!loading && !error && addresses.length > 0 ? (
              <div className="ss-address-card-grid">
                {addresses.map(address => {
                  const result = coverage[address.id];
                  return (
                    <article
                      className={`ss-address-card ${address.is_default ? 'is-default' : ''}`}
                      key={address.id}
                    >
                      <div className="ss-address-card-top">
                        <span className="ss-address-type-mark" aria-hidden="true">
                          ⌖
                        </span>
                        <div className="ss-address-card-title">
                          <h3>{address.label?.trim() || 'Delivery address'}</h3>
                          <p>{address.city}</p>
                        </div>
                        {address.is_default ? (
                          <span className="ss-address-default">Default</span>
                        ) : null}
                      </div>
                      <div className="ss-address-recipient">
                        <strong>{address.recipient_name}</strong>
                        <span>{address.phone}</span>
                      </div>
                      <p className="ss-address-lines">{addressLines(address)}</p>
                      {address.delivery_instructions ? (
                        <p className="ss-address-instructions">
                          <strong>Delivery note:</strong> {address.delivery_instructions}
                        </p>
                      ) : null}
                      <div className="ss-address-coverage-row">
                        {result ? (
                          <span
                            className={`ss-address-coverage-chip ${result.serviceable ? 'is-available' : 'is-unavailable'}`}
                          >
                            {result.serviceable ? 'Coverage available' : 'Not serviceable'}
                          </span>
                        ) : (
                          <span className="ss-address-coverage-chip is-unchecked">
                            Coverage not checked
                          </span>
                        )}
                        <button
                          type="button"
                          className="ss-address-text-action"
                          onClick={() => void checkSaved(address)}
                          disabled={Boolean(pending)}
                        >
                          {pending === `coverage-${address.id}` ? 'Checking…' : 'Check coverage'}
                        </button>
                      </div>
                      {result ? <Coverage value={result} /> : null}
                      <div className="ss-address-card-actions">
                        <button
                          type="button"
                          className="ss-address-action-primary"
                          onClick={() => selectEdit(address)}
                          disabled={Boolean(pending)}
                        >
                          Edit address
                        </button>
                        {!address.is_default ? (
                          <button
                            type="button"
                            className="ss-address-action-secondary"
                            onClick={() => setConfirmAction({ kind: 'default', address })}
                            disabled={Boolean(pending)}
                          >
                            Make default
                          </button>
                        ) : null}
                        <button
                          type="button"
                          className="ss-address-delete"
                          onClick={() => setConfirmAction({ kind: 'delete', address })}
                          disabled={Boolean(pending)}
                        >
                          Delete
                        </button>
                      </div>
                    </article>
                  );
                })}
              </div>
            ) : null}
          </section>
          <aside className="ss-address-side" aria-label="Address book information">
            <section className="ss-address-side-card">
              <span className="ss-address-side-icon" aria-hidden="true">
                ✓
              </span>
              <h2>Before you check out</h2>
              <p>
                Choose a saved address during checkout. SmartStock checks delivery coverage and
                calculates the current delivery quote for that order.
              </p>
              <Link href="/checkout">
                Review checkout <span aria-hidden="true">→</span>
              </Link>
            </section>
            <section className="ss-address-side-note">
              <strong>Good to know</strong>
              <p>
                An address can be saved even when it is outside an active delivery zone. Coverage is
                checked again when you request a checkout quote.
              </p>
            </section>
          </aside>
        </div>
      </div>

      {editor ? (
        <FocusedDialog
          title={editId === null ? 'Add a delivery address' : 'Edit delivery address'}
          description="Enter the recipient and location details exactly as the delivery team should use them."
          onClose={closeEditor}
          busy={Boolean(pending)}
        >
          <AddressEditorFields
            draft={draft}
            setDraft={setDraft}
            editId={editId}
            pending={pending}
            formError={formError}
            setFormError={setFormError}
            draftCoverage={draftCoverage}
            setDraftCoverage={setDraftCoverage}
            onSubmit={event => void save(event)}
            onCheck={() => void checkDraft()}
            onClose={closeEditor}
          />
        </FocusedDialog>
      ) : null}

      {confirmAction ? (
        <ConfirmationDialog
          title={
            confirmAction.kind === 'delete'
              ? 'Delete saved address?'
              : 'Make this your default address?'
          }
          intent={confirmAction.kind === 'delete' ? 'danger' : 'primary'}
          description={
            confirmAction.kind === 'delete'
              ? `This removes “${confirmAction.address.label || confirmAction.address.recipient_name}” from your saved address book. This cannot be undone.`
              : `“${confirmAction.address.label || confirmAction.address.recipient_name}” will become your default saved address. You can change this later.`
          }
          confirmText={confirmAction.kind === 'delete' ? 'Delete address' : 'Make default'}
          busy={pending === `${confirmAction.kind}-${confirmAction.address.id}`}
          onCancel={() => setConfirmAction(null)}
          onConfirm={() => void confirm()}
        />
      ) : null}
    </div>
  );
}
