'use client';
import { useRef, useState, type FormEvent } from 'react';
import { FocusedDialog } from '@/components/focused-dialog';
import {
  AddressEditorFields,
  emptyForm,
  formFrom,
  payloadFrom,
} from '@/features/account/address-editor-fields';
import type { Address, Serviceability, createCheckoutClient } from './checkout-client.ts';

export function CheckoutAddressEditor({
  address,
  client,
  onClose,
  onSaved,
}: {
  address: Address | null;
  client: ReturnType<typeof createCheckoutClient>;
  onClose: () => void;
  onSaved: (address: Address) => void;
}) {
  const [draft, setDraft] = useState(() => (address ? formFrom(address) : emptyForm()));
  const [pending, setPending] = useState('');
  const [formError, setFormError] = useState('');
  const [draftCoverage, setDraftCoverage] = useState<Serviceability | null>(null);
  const busy = useRef(false);
  const run = async (kind: string, work: () => Promise<void>) => {
    if (busy.current) return;
    busy.current = true;
    setPending(kind);
    setFormError('');
    try {
      await work();
    } catch (error) {
      setFormError(error instanceof Error ? error.message : 'Address request failed.');
    } finally {
      busy.current = false;
      setPending('');
    }
  };
  const save = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void run('save', async () => {
      const payload = payloadFrom(draft, !address);
      const saved = address
        ? await client.updateAddress(address.id, payload)
        : await client.createAddress(payload);
      onSaved(saved);
    });
  };
  const check = () =>
    void run('draft-coverage', async () => {
      setDraftCoverage(null);
      setDraftCoverage(
        await client.checkDraft({
          city: draft.city,
          area: draft.area,
          postal_code: draft.postal_code,
        })
      );
    });
  return (
    <FocusedDialog
      title={address ? 'Edit delivery address' : 'Add a delivery address'}
      description="Save your delivery details without leaving checkout. Prices and coverage will be checked again."
      busy={Boolean(pending)}
      onClose={onClose}
    >
      <AddressEditorFields
        draft={draft}
        setDraft={setDraft}
        editId={address?.id ?? null}
        pending={pending}
        formError={formError}
        setFormError={setFormError}
        draftCoverage={draftCoverage}
        setDraftCoverage={setDraftCoverage}
        onSubmit={save}
        onCheck={check}
        onClose={onClose}
      />
    </FocusedDialog>
  );
}
