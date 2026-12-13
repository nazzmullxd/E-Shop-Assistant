'use client';
import { useMutation } from '@/lib/use-mutation';
import { useResource } from '@/lib/use-resource';
import { resourceScope } from '@/lib/resource-state.ts';
import { TableButton } from '@/components/table-button';

/* Authenticated object URLs cannot use Next/Image optimization. */
/* eslint-disable @next/next/no-img-element */
import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { useManagerAuth } from '@/features/auth/manager-auth-provider';
import { canManage } from '@/features/workspace/workspace-access.ts';
import {
  createCatalogMediaClient,
  MEDIA_PERMISSIONS,
  MAX_IMAGE_BYTES,
  type ImageRecord,
  type ImageMetadata,
  catalogErrorMessage,
} from './catalog-admin-client.ts';
import { FormField } from '@/components/forms';
import { Notice } from '@/components/states';
import { TableMessage } from '@/components/admin-table';
import { FocusedDialog, ConfirmationDialog } from '@/components/focused-dialog';
import { ManagerIcon } from '@/features/workspace/manager-icons';

function AdminPreview({ productId, id, alt }: { productId: number; id: number; alt: string }) {
  const { session, user, permissions } = useManagerAuth();
  const [url, setUrl] = useState<string | null>(null);
  const [failure, setFailure] = useState(false);
  const rights = permissions.join('|');
  /* eslint-disable react-hooks/set-state-in-effect -- Synchronize the private preview with its resource and revoke browser object URLs. */
  useEffect(() => {
    let live = true;
    let objectUrl: string | null = null;
    setUrl(null);
    setFailure(false);
    void createCatalogMediaClient(session, () => permissions)
      .preview(productId, id)
      .then(blob => {
        if (!live) return;
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      })
      .catch(() => {
        if (live) setFailure(true);
      });
    return () => {
      live = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session, user?.id, rights, productId, id]);
  /* eslint-enable react-hooks/set-state-in-effect */
  return url ? (
    <img src={url} alt={alt} className="ss-product-image-preview" />
  ) : (
    <div className="ss-product-image-placeholder" role="status">
      {failure ? 'Preview unavailable' : 'Loading image…'}
    </div>
  );
}
const blank = (): ImageMetadata => ({ alt_text: '', sort_order: 0, is_primary: false });
function ImageFields({
  form,
  setForm,
  disabled,
}: {
  form: ImageMetadata;
  setForm: (x: ImageMetadata) => void;
  disabled: boolean;
}) {
  return (
    <div className="ss-product-fields">
      <div className="ss-product-fields-grid">
        <FormField
          id="image-alt"
          label="Alternative text"
          maxLength={255}
          value={form.alt_text ?? ''}
          disabled={disabled}
          onChange={e => setForm({ ...form, alt_text: e.target.value })}
          hint="Describe the product image for customers using assistive technology."
        />
        <FormField
          id="image-order"
          label="Display order"
          type="number"
          required
          step="1"
          value={form.sort_order}
          disabled={disabled}
          onChange={e => setForm({ ...form, sort_order: e.target.value })}
          hint="Lower sort-order values appear earlier in the gallery."
        />
      </div>
      <label className="ss-product-check-single">
        <input
          type="checkbox"
          checked={form.is_primary}
          disabled={disabled}
          onChange={e => setForm({ ...form, is_primary: e.target.checked })}
        />
        <span>Set as primary product image</span>
      </label>
    </div>
  );
}
export function ProductImages({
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
  const canWrite = canManage(user, permissions, MEDIA_PERMISSIONS.images);
  const scope = resourceScope(user?.id, rights, status, productId);
  const load = useCallback(
    () => createCatalogMediaClient(session, () => session.snapshot().permissions).images(productId),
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
  const [file, setFile] = useState<File | null>(null);
  const [filePreview, setFilePreview] = useState<string | null>(null);
  const [meta, setMeta] = useState<ImageMetadata>(blank);
  const [editor, setEditor] = useState<'upload' | number | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<ImageRecord | null>(null);

  const { busy, run } = useMutation(scope, {
    onError: err => setError(catalogErrorMessage(err)),
    onStart: () => {
      setError('');
      setMessage('');
    },
    onBusyChange,
  });
  const uploading = busy && editor === 'upload';
  /* eslint-disable react-hooks/set-state-in-effect -- Create and dispose the browser URL for the selected upload file. */
  useEffect(() => {
    if (!file || !['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) return;
    const objectUrl = URL.createObjectURL(file);
    setFilePreview(objectUrl);
    return () => {
      URL.revokeObjectURL(objectUrl);
      setFilePreview(null);
    };
  }, [file]);
  /* eslint-enable react-hooks/set-state-in-effect */
  function refresh(notifyParent = false) {
    setError('');
    reload();
    if (notifyParent) onChanged();
  }
  function beginUpload() {
    setEditor('upload');
    setFile(null);
    setMeta(blank());
    setError('');
    setMessage('');
  }
  function beginEdit(image: ImageRecord) {
    setEditor(image.id);
    setMeta({
      alt_text: image.alt_text ?? '',
      sort_order: image.sort_order,
      is_primary: image.is_primary,
    });
    setError('');
  }
  function close() {
    if (busy) return;
    setEditor(null);
    setFile(null);
    setError('');
  }
  function onPick(next: File | null) {
    setError('');
    if (!next) {
      setFile(null);
      return;
    }
    const mimeOk = ['image/jpeg', 'image/png', 'image/webp'].includes(next.type);
    const extensionOk = /\.(jpe?g|png|webp)$/i.test(next.name);
    if (!mimeOk || !extensionOk || next.size === 0 || next.size > MAX_IMAGE_BYTES) {
      setFile(null);
      setError(
        'Choose a JPEG, PNG or WebP file between 1 byte and 5 MiB with a matching filename.'
      );
      return;
    }
    setFile(next);
  }
  const api = createCatalogMediaClient(session, () => session.snapshot().permissions);
  async function upload(e: FormEvent) {
    e.preventDefault();
    if (busy || !canWrite || editor !== 'upload' || !file) return;
    await run(
      async () => {
        try {
          return await api.uploadImage(productId, file, meta);
        } catch (err) {
          if (err instanceof Error && 'code' in err && err.code === 'NETWORK_ERROR') {
            throw new Error(
              catalogErrorMessage(err) +
                ' Upload status may be uncertain; refresh the image list before retrying.'
            );
          }
          throw err;
        }
      },
      () => {
        setFile(null);
        setMeta(blank());
        setEditor(null);
        setMessage('Image uploaded.');
        refresh(true);
      }
    );
  }
  async function saveImage(e: FormEvent) {
    e.preventDefault();
    if (busy || !canWrite || typeof editor !== 'number') return;
    await run(
      () => api.updateImage(productId, editor, meta),
      () => {
        setEditor(null);
        setMessage('Image details updated.');
        refresh(true);
      }
    );
  }
  async function makePrimary(image: ImageRecord) {
    if (busy || !canWrite || image.is_primary) return;
    await run(
      () =>
        api.updateImage(productId, image.id, {
          alt_text: image.alt_text ?? '',
          sort_order: image.sort_order,
          is_primary: true,
        }),
      () => {
        setMessage('Primary image updated.');
        refresh(true);
      }
    );
  }
  async function removeImage() {
    if (busy || !canWrite || !deleteTarget) return;
    await run(
      () => api.deleteImage(productId, deleteTarget.id),
      () => {
        setEditor(null);
        setMessage('Image deleted.');
        refresh(true);
      },
      () => setDeleteTarget(null)
    );
  }
  return (
    <section className="ss-product-panel" aria-label="Product images">
      <div className="ss-product-surface-heading ss-product-section-head">
        <div>
          <h2>Image library</h2>
          <p>
            Authenticated previews, alternative text and gallery order. Supported uploads: JPEG, PNG
            or WebP, up to 5 MiB.
          </p>
        </div>
        <div className="ss-product-head-actions">
          <TableButton
            type="button"
            variant="secondary"
            disabled={busy || loading}
            onClick={() => refresh()}
          >
            <ManagerIcon name="refresh" size={16} />
            Refresh
          </TableButton>
          {canWrite ? (
            <TableButton type="button" variant="primary" disabled={busy} onClick={beginUpload}>
              <ManagerIcon name="plus" size={16} />
              Upload image
            </TableButton>
          ) : null}
        </div>
      </div>
      {message ? <Notice tone="success">{message}</Notice> : null}
      {error && editor === null ? <Notice tone="danger">{error}</Notice> : null}
      {loading ? (
        <TableMessage
          kind="loading"
          title="Loading images"
          message="Retrieving product image records…"
        />
      ) : loadError ? (
        <TableMessage kind="error" title="Unable to load images" message={loadError}>
          <TableButton variant="secondary" type="button" onClick={() => refresh()}>
            Retry
          </TableButton>
        </TableMessage>
      ) : items.length === 0 ? (
        <TableMessage
          kind="empty"
          title="No product images"
          message="Upload a product photo to start the gallery. Images are stored and served through the existing backend."
        />
      ) : (
        <div className="ss-product-gallery">
          {[...items]
            .sort((a, b) => a.sort_order - b.sort_order || a.id - b.id)
            .map(image => (
              <article key={image.id} className="ss-product-image-card">
                <div className="ss-product-image-frame">
                  <AdminPreview
                    productId={productId}
                    id={image.id}
                    alt={image.alt_text || `Product image ${image.id}`}
                  />
                  {image.is_primary ? (
                    <span className="ss-product-primary-label">Primary</span>
                  ) : null}
                </div>
                <div className="ss-product-image-info">
                  <strong>{image.alt_text || `Image #${image.id}`}</strong>
                  <span>
                    Image #{image.id} · Display order {image.sort_order}
                  </span>
                </div>
                {canWrite ? (
                  <div className="ss-product-image-actions">
                    <TableButton
                      type="button"
                      variant="secondary"
                      disabled={busy}
                      onClick={() => beginEdit(image)}
                    >
                      Edit details
                    </TableButton>
                    {!image.is_primary ? (
                      <TableButton
                        type="button"
                        variant="ghost"
                        disabled={busy}
                        onClick={() => void makePrimary(image)}
                      >
                        Make primary
                      </TableButton>
                    ) : null}
                    <TableButton
                      type="button"
                      variant="danger"
                      disabled={busy}
                      onClick={() => setDeleteTarget(image)}
                      aria-label={`Delete image ${image.id}`}
                    >
                      Delete
                    </TableButton>
                  </div>
                ) : null}
              </article>
            ))}
        </div>
      )}
      {!canWrite ? (
        <p className="ss-product-permission-note">
          Image management requires catalog.products.manage permission.
        </p>
      ) : null}
      {editor === 'upload' && canWrite ? (
        <FocusedDialog
          title="Upload product image"
          description="Files are uploaded to FastAPI through an authenticated request. Progress is indeterminate until the server responds."
          busy={busy}
          onClose={close}
        >
          <form className="ss-product-edit-form" onSubmit={e => void upload(e)}>
            {error ? <Notice tone="danger">{error}</Notice> : null}
            <div className="ss-product-upload-zone">
              <label className="form-label" htmlFor="product-image-file">
                Select an image (JPEG, PNG or WebP, maximum 5 MiB)
              </label>
              <input
                id="product-image-file"
                className="form-control"
                type="file"
                accept="image/jpeg,image/png,image/webp"
                required
                disabled={busy}
                onChange={e => onPick(e.target.files?.[0] ?? null)}
              />
              {file ? (
                <p>
                  {file.name} · {(file.size / 1024 / 1024).toFixed(2)} MiB
                </p>
              ) : null}
              {file && filePreview ? (
                <img
                  className="ss-product-upload-preview"
                  src={filePreview}
                  alt="Preview of the image selected for upload"
                />
              ) : null}
            </div>
            <ImageFields form={meta} setForm={setMeta} disabled={busy} />
            {uploading ? (
              <div className="ss-product-upload-state" role="status">
                <progress aria-label="Image upload in progress" /> Uploading image…
              </div>
            ) : null}
            <div className="ss-dialog-actions">
              <TableButton variant="secondary" disabled={busy} type="button" onClick={close}>
                Cancel
              </TableButton>
              <TableButton variant="primary" type="submit" disabled={busy || !file}>
                {uploading ? 'Uploading…' : 'Upload image'}
              </TableButton>
            </div>
            <p className="ss-product-permission-note">
              If the network disconnects after submission, check the image gallery before retrying
              to avoid duplicates.
            </p>
          </form>
        </FocusedDialog>
      ) : null}
      {typeof editor === 'number' && canWrite ? (
        <FocusedDialog
          title={`Edit image #${editor}`}
          description="Change alternative text, display order or primary-image status. Changes take effect only after FastAPI confirms them."
          busy={busy}
          onClose={close}
        >
          <form className="ss-product-edit-form" onSubmit={e => void saveImage(e)}>
            {error ? <Notice tone="danger">{error}</Notice> : null}
            <ImageFields form={meta} setForm={setMeta} disabled={busy} />
            <div className="ss-dialog-actions">
              <TableButton type="button" variant="secondary" disabled={busy} onClick={close}>
                Cancel
              </TableButton>
              <TableButton type="submit" variant="primary" disabled={busy}>
                {busy ? 'Saving…' : 'Save image details'}
              </TableButton>
            </div>
          </form>
        </FocusedDialog>
      ) : null}
      {deleteTarget ? (
        <ConfirmationDialog
          title="Delete this product image?"
          description={`Image #${deleteTarget.id} will be deleted. If it is primary, FastAPI may promote another image.`}
          confirmText="Delete image"
          busy={busy}
          onCancel={() => setDeleteTarget(null)}
          onConfirm={() => void removeImage()}
        />
      ) : null}
    </section>
  );
}
