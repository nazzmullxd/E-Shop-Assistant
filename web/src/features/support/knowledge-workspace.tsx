'use client';

import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { useManagerAuth } from '@/features/auth/manager-auth-provider';
import { canManage } from '@/features/workspace/workspace-access.ts';
import {
  createKnowledgeClient,
  type Article,
  type ArticleWrite,
  type SupportPage,
  type SupportRequest,
} from './support-client.ts';
import { FormField, TextareaField } from '@/components/forms';

const blank: ArticleWrite = { slug: '', title: '', category: '', content: '', is_published: false };

function KnowledgeEditor({ request }: { request: SupportRequest }) {
  const api = useMemo(() => createKnowledgeClient(request), [request]);
  const [page, setPage] = useState<SupportPage<Article> | null>(null);
  const [offset, setOffset] = useState(0);
  const [reload, setReload] = useState(0);
  const [draft, setDraft] = useState<ArticleWrite>(blank);
  const [id, setId] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [uncertain, setUncertain] = useState(false);
  const mounted = useRef(false);
  const gate = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  useEffect(() => {
    let active = true;
    api
      .list(offset)
      .then(value => {
        if (active) {
          setPage(value);
          setError('');
          setUncertain(false);
        }
      })
      .catch(error => {
        if (active) {
          setPage(null);
          setError(error instanceof Error ? error.message : 'Help articles could not be loaded.');
        }
      });
    return () => {
      active = false;
    };
  }, [api, offset, reload]);
  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (gate.current || uncertain) return;
    gate.current = true;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const article = await api.save(draft, id);
      if (!mounted.current) return;
      setId(article.id);
      setDraft({
        slug: article.slug,
        title: article.title,
        category: article.category,
        content: article.content,
        is_published: article.is_published,
      });
      setNotice(
        article.is_published ? 'Article published for customer assistance.' : 'Draft saved.'
      );
      setReload(value => value + 1);
    } catch (error) {
      if (!mounted.current) return;
      setError(error instanceof Error ? error.message : 'The article could not be saved.');
      if (
        error instanceof TypeError ||
        (typeof error === 'object' &&
          error !== null &&
          'status' in error &&
          typeof error.status === 'number' &&
          (error.status === 0 || error.status >= 500))
      ) {
        setUncertain(true);
        setNotice(
          'The save could not be confirmed. Refresh and inspect the saved article before retrying.'
        );
      }
    } finally {
      gate.current = false;
      if (mounted.current) setBusy(false);
    }
  };
  const edit = (article: Article | null) => {
    if (busy) return;
    setId(article?.id ?? null);
    setDraft(
      article
        ? {
            slug: article.slug,
            title: article.title,
            category: article.category,
            content: article.content,
            is_published: article.is_published,
          }
        : blank
    );
    setNotice('');
  };
  return (
    <section className="ss-support-workspace" aria-labelledby="knowledge-heading">
      <div className="ss-support-heading">
        <div>
          <h1 id="knowledge-heading">Published help</h1>
          <p>Maintain the store policies and guidance used by the customer assistant.</p>
        </div>
        <button
          type="button"
          className="btn btn-outline-secondary"
          disabled={busy}
          onClick={() => setReload(value => value + 1)}
        >
          Refresh
        </button>
      </div>
      {error && (
        <p className="alert alert-danger" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <p className="alert alert-info" role="status">
          {notice}
        </p>
      )}
      <div className="ss-support-columns">
        <aside className="ss-support-card" aria-label="Help articles">
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy}
            onClick={() => edit(null)}
          >
            New article
          </button>
          <ul className="ss-support-list">
            {page?.items.map(article => (
              <li key={article.id}>
                <button
                  type="button"
                  aria-pressed={article.id === id}
                  disabled={busy}
                  onClick={() => edit(article)}
                >
                  <strong>{article.title}</strong>
                  <span>
                    {article.category} · {article.is_published ? 'Published' : 'Draft'}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {page?.items.length === 0 && <p>No help articles have been created.</p>}
          {page && (
            <nav className="ss-support-pagination" aria-label="Article pages">
              <button
                type="button"
                disabled={busy || offset === 0}
                onClick={() => setOffset(Math.max(0, offset - 20))}
              >
                Previous
              </button>
              <span>{page.total} articles</span>
              <button
                type="button"
                disabled={busy || offset + 20 >= page.total}
                onClick={() => setOffset(offset + 20)}
              >
                Next
              </button>
            </nav>
          )}
        </aside>
        <form className="ss-support-card" onSubmit={save}>
          <h2>{id === null ? 'New help article' : 'Edit help article'}</h2>
          <FormField
            id="help-title"
            label="Title"
            required
            minLength={3}
            maxLength={220}
            disabled={busy}
            value={draft.title}
            onChange={event => setDraft({ ...draft, title: event.target.value })}
          />
          <FormField
            id="help-slug"
            label="Slug"
            hint="Lowercase words separated by hyphens."
            required
            minLength={3}
            maxLength={180}
            pattern="[a-z0-9]+(-[a-z0-9]+)*"
            disabled={busy}
            value={draft.slug}
            onChange={event => setDraft({ ...draft, slug: event.target.value })}
          />
          <FormField
            id="help-category"
            label="Category"
            required
            minLength={2}
            maxLength={80}
            disabled={busy}
            value={draft.category}
            onChange={event => setDraft({ ...draft, category: event.target.value })}
          />
          <TextareaField
            id="help-content"
            label="Article content"
            required
            minLength={10}
            maxLength={12000}
            rows={10}
            disabled={busy}
            value={draft.content}
            onChange={event => setDraft({ ...draft, content: event.target.value })}
          />
          <label className="ss-support-check">
            <input
              type="checkbox"
              checked={draft.is_published}
              disabled={busy}
              onChange={event => setDraft({ ...draft, is_published: event.target.checked })}
            />{' '}
            Publish for customer assistance
          </label>
          <button type="submit" className="btn btn-primary" disabled={busy || uncertain}>
            {busy ? 'Saving…' : 'Save article'}
          </button>
        </form>
      </div>
    </section>
  );
}

export function KnowledgeWorkspace() {
  const { user, permissions, session } = useManagerAuth();
  if (!canManage(user, permissions, 'knowledge_base.manage')) {
    return <p role="alert">Help article management access is required.</p>;
  }
  return <KnowledgeEditor key={`${user?.id}:${permissions.join('|')}`} request={session.request} />;
}
