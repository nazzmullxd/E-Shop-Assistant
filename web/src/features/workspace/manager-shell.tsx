'use client';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { useManagerAuth } from '@/features/auth/manager-auth-provider';
import {
  canManage,
  MANAGER_LINKS,
  managerLoginHref,
  requiredManagerPermission,
  MANAGER_SECTIONS,
  managerPageInfo,
  activeManagerLink,
  managerInitials,
  staffRoleLabel,
} from './workspace-access.ts';
import { ManagerIcon, type ManagerIconName } from './manager-icons';
import { Notice, SurfaceCard } from '@/components/states';

const SIDEBAR_PREF = 'smartstock:ui02:compact-sidebar'; // A visual preference, never session state.
export function ManagerShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { status, user, permissions, session } = useManagerAuth();
  const [checkedPath, setCheckedPath] = useState('');
  const [logoutError, setLogoutError] = useState('');
  const [logoutBusy, setLogoutBusy] = useState(false);
  const [compact, setCompact] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const drawerButton = useRef<HTMLButtonElement>(null);
  const drawerClose = useRef<HTMLButtonElement>(null);
  const drawerAside = useRef<HTMLElement>(null);
  const required = requiredManagerPermission(pathname);
  const page = managerPageInfo(pathname);

  /* eslint-disable react-hooks/set-state-in-effect -- Read the browser sidebar preference after hydration. */
  useEffect(() => {
    try {
      setCompact(window.localStorage.getItem(SIDEBAR_PREF) === '1');
    } catch {
      /* preference unavailable */
    }
  }, []);
  /* eslint-enable react-hooks/set-state-in-effect */
  /* eslint-disable react-hooks/set-state-in-effect -- Close the sidebar drawer after a committed route change. */
  useEffect(() => {
    setDrawerOpen(false);
  }, [pathname]);
  /* eslint-enable react-hooks/set-state-in-effect */
  useEffect(() => {
    if (!drawerOpen) return;
    const keyHandler = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setDrawerOpen(false);
        drawerButton.current?.focus();
      }
      if (event.key === 'Tab') {
        const focusables = Array.from(
          drawerAside.current?.querySelectorAll<HTMLElement>('a[href],button:not([disabled])') ?? []
        ).filter(element => element.getClientRects().length > 0);
        if (!focusables.length) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener('keydown', keyHandler);
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    drawerClose.current?.focus();
    return () => {
      document.removeEventListener('keydown', keyHandler);
      document.body.style.overflow = previous;
    };
  }, [drawerOpen]);
  useEffect(() => {
    let cancelled = false;
    if (status === 'authenticated') {
      void session
        .revalidate()
        .catch(() => {})
        .finally(() => {
          if (!cancelled) setCheckedPath(pathname);
        });
    }
    return () => {
      cancelled = true;
    };
  }, [pathname, session, status]);
  useEffect(() => {
    if (status === 'guest' || status === 'wrong_role' || status === 'forbidden') {
      router.replace(managerLoginHref(pathname));
    }
  }, [pathname, router, status]);
  const signOut = async () => {
    if (logoutBusy) return;
    setLogoutBusy(true);
    setLogoutError('');
    try {
      await session.logout();
      router.replace('/manager/login');
      router.refresh();
    } catch (error) {
      setLogoutError(
        (error instanceof Error ? error.message : 'Logout request failed.') +
          ' The local session is cleared; confirm server revocation before using this browser again.'
      );
    } finally {
      setLogoutBusy(false);
    }
  };
  const toggleCompact = () =>
    setCompact(value => {
      const next = !value;
      try {
        window.localStorage.setItem(SIDEBAR_PREF, next ? '1' : '0');
      } catch {
        /* optional preference */
      }
      return next;
    });
  const pending = status === 'checking' || (status === 'authenticated' && checkedPath !== pathname);
  const allowed =
    status === 'authenticated' && !pending && canManage(user, permissions, required ?? null);
  // Effective backend permissions determine every visible workspace link.
  const visibleLinks = allowed
    ? MANAGER_LINKS.filter(link => canManage(user, permissions, link.permission))
    : [];
  const initials = managerInitials(user?.full_name);

  return (
    <div
      className={`ss-manager-workspace ${compact ? 'ss-manager-compact' : ''} ${drawerOpen ? 'ss-manager-drawer-open' : ''}`}
    >
      {allowed ? (
        <>
          <button
            type="button"
            className="ss-manager-drawer-scrim"
            aria-label="Close navigation"
            tabIndex={drawerOpen ? 0 : -1}
            onClick={() => {
              setDrawerOpen(false);
              drawerButton.current?.focus();
            }}
          />
          <aside
            ref={drawerAside}
            id="ss-manager-sidebar"
            className="ss-manager-sidebar"
            aria-label="Manager sidebar"
          >
            <div className="ss-manager-brand-row">
              <Link
                className="ss-manager-brand"
                href="/manager"
                aria-label="SmartStock Manager overview"
                onClick={() => setDrawerOpen(false)}
              >
                <span className="ss-manager-brand-mark">S</span>
                <span className="ss-manager-brand-name">
                  SmartStock<small>MANAGER CONSOLE</small>
                </span>
              </Link>
              <button
                ref={drawerClose}
                type="button"
                className="ss-manager-drawer-close"
                onClick={() => {
                  setDrawerOpen(false);
                  drawerButton.current?.focus();
                }}
                aria-label="Close menu"
              >
                <ManagerIcon name="close" size={19} />
              </button>
            </div>
            <div className="ss-manager-sidebar-middle">
              <nav className="ss-manager-navigation manager-nav" aria-label="Manager sections">
                {MANAGER_SECTIONS.map(section => {
                  const links = section.items.flatMap(item => {
                    const link = visibleLinks.find(link => link.href === item.href);
                    return link ? [{ ...link, icon: item.icon as ManagerIconName }] : [];
                  });
                  return links.length ? (
                    <div className="ss-manager-nav-group" key={section.title}>
                      <span className="ss-manager-nav-heading">{section.title}</span>
                      {links.map(link => (
                        <Link
                          key={link.href}
                          href={link.href}
                          title={compact ? link.label : undefined}
                          aria-label={link.label}
                          className="ss-manager-nav-link"
                          aria-current={activeManagerLink(pathname, link.href) ? 'page' : undefined}
                          onClick={() => setDrawerOpen(false)}
                        >
                          <ManagerIcon name={link.icon} size={19} />
                          <span className="ss-manager-link-label">{link.label}</span>
                          {activeManagerLink(pathname, link.href) ? (
                            <span className="ss-manager-link-current" />
                          ) : null}
                        </Link>
                      ))}
                    </div>
                  ) : null;
                })}
              </nav>
              <div className="ss-manager-sidebar-note">
                <ManagerIcon name="lock" size={16} />
                <span>
                  Secure staff workspace
                  <br />
                  <small>Access is permission controlled</small>
                </span>
              </div>
            </div>
            <div className="ss-manager-sidebar-bottom">
              <span className="ss-manager-user-avatar" aria-hidden="true">
                {initials}
              </span>
              <div className="ss-manager-sidebar-profile">
                <strong>{user?.full_name || 'Staff account'}</strong>
                <small>{staffRoleLabel(user?.role)}</small>
              </div>
              <button
                type="button"
                className="ss-manager-sidebar-collapse"
                aria-label={compact ? 'Expand sidebar' : 'Collapse sidebar'}
                title={compact ? 'Expand sidebar' : 'Collapse sidebar'}
                aria-pressed={compact}
                onClick={toggleCompact}
              >
                <ManagerIcon name="panel" size={18} />
              </button>
            </div>
          </aside>
        </>
      ) : null}
      <div className="ss-manager-main-column">
        <header className="ss-manager-topbar">
          <div className="ss-manager-topbar-leading">
            {allowed ? (
              <button
                ref={drawerButton}
                className="ss-manager-menu-trigger"
                type="button"
                aria-controls="ss-manager-sidebar"
                aria-expanded={drawerOpen}
                aria-label="Open manager menu"
                onClick={() => setDrawerOpen(true)}
              >
                <ManagerIcon name="menu" size={20} />
              </button>
            ) : null}
            <div className="ss-manager-crumbs" aria-label="Breadcrumb">
              <Link href="/manager">Workspace</Link>
              <ManagerIcon name="chevron" size={14} />
              {page.parent ? (
                <>
                  {page.parent === 'Catalog' || page.parent === 'Operations' ? (
                    <span className="ss-manager-crumb-section">{page.parent}</span>
                  ) : (
                    <Link href={page.href}>{page.parent}</Link>
                  )}
                  <ManagerIcon name="chevron" size={14} />
                </>
              ) : null}
              <span aria-current="page">{page.title}</span>
            </div>
          </div>
          {allowed ? (
            <div className="ss-manager-topbar-actions">
              <span className="ss-manager-staff-chip">
                <span className="ss-manager-staff-dot" />
                {staffRoleLabel(user?.role)}
              </span>
              <button
                type="button"
                className="ss-manager-logout"
                disabled={logoutBusy}
                onClick={() => void signOut()}
              >
                <ManagerIcon name="logout" size={17} />
                <span>{logoutBusy ? 'Signing out…' : 'Sign out'}</span>
              </button>
            </div>
          ) : null}
        </header>
        <main id="main-content" className="ss-manager-content manager-page" tabIndex={-1}>
          {logoutError ? <Notice tone="danger">{logoutError}</Notice> : null}
          {pending ? (
            <SurfaceCard>
              <p role="status" className="manager-muted mb-0">
                Checking manager permissions…
              </p>
            </SurfaceCard>
          ) : status === 'unavailable' ? (
            <SurfaceCard>
              <Notice tone="warning">
                Unable to confirm your staff session. Protected content is unavailable.
              </Notice>
              <div className="d-flex gap-2">
                <button
                  className="btn btn-outline-primary"
                  type="button"
                  onClick={() => void session.bootstrap().catch(() => {})}
                >
                  Retry session check
                </button>
                <button
                  className="btn btn-outline-secondary"
                  type="button"
                  onClick={() =>
                    void session
                      .logout()
                      .then(() => router.replace('/manager/login'))
                      .catch(() => {})
                  }
                >
                  Retry server logout
                </button>
              </div>
            </SurfaceCard>
          ) : !allowed ? (
            <SurfaceCard>
              {status === 'authenticated' ? (
                <Notice tone="danger">
                  You do not have permission to view this manager section.
                </Notice>
              ) : (
                <Notice tone="warning">Manager sign-in required.</Notice>
              )}
              <Link href={status === 'authenticated' ? '/manager' : managerLoginHref(pathname)}>
                {status === 'authenticated' ? 'Manager dashboard' : 'Staff sign in'}
              </Link>
            </SurfaceCard>
          ) : (
            children
          )}
        </main>
        {allowed ? (
          <footer className="ss-manager-footer">
            SmartStock operations · Actions and data are authorized by FastAPI
          </footer>
        ) : null}
      </div>
    </div>
  );
}
