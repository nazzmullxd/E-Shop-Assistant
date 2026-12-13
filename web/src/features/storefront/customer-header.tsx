'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { useCustomerAuth } from '@/features/auth/auth-provider';
import { CART_CHANGED_EVENT, createCartClient } from '@/features/cart/cart-client.ts';
import { StorefrontIcon } from './storefront-icons';

const guestLinks = [
  { label: 'Home', href: '/' },
  { label: 'Products', href: '/products' },
] as const;
const customerLinks = [
  { label: 'Home', href: '/' },
  { label: 'Products', href: '/products' },
  { label: 'My orders', href: '/orders' },
  { label: 'AI assistant', href: '/assistant' },
  { label: 'Saved addresses', href: '/addresses' },
  { label: 'Support', href: '/support' },
  { label: 'My account', href: '/account' },
] as const;

export function CustomerHeader() {
  const pathname = usePathname();
  const { status, user, session } = useCustomerAuth();
  const authenticated = status === 'authenticated';
  const checking = status === 'checking';
  const [cartCount, setCartCount] = useState<{ owner: number; count: number } | null>(null);
  const owner = authenticated ? user?.id : undefined;
  /* eslint-disable react-hooks/set-state-in-effect -- Clear the cart badge when the external authentication session changes. */
  useEffect(() => {
    let active = true;
    let version = 0;
    if (owner === undefined) {
      setCartCount(null);
      return;
    }
    const refresh = async () => {
      const current = ++version;
      try {
        const cart = await createCartClient(session.request).getCart();
        if (active && current === version && session.snapshot().user?.id === owner) {
          setCartCount({ owner, count: cart.items.length });
        }
      } catch {
        if (active && current === version) setCartCount(null);
      }
    };
    void refresh();
    window.addEventListener(CART_CHANGED_EVENT, refresh);
    window.addEventListener('focus', refresh);
    return () => {
      active = false;
      window.removeEventListener(CART_CHANGED_EVENT, refresh);
      window.removeEventListener('focus', refresh);
    };
  }, [owner, session]);
  /* eslint-enable react-hooks/set-state-in-effect */
  const count = owner !== undefined && cartCount?.owner === owner ? cartCount.count : null;
  const [menuOpen, setMenuOpen] = useState(false);
  const [logoutError, setLogoutError] = useState('');
  const [busy, setBusy] = useState(false);
  const menuToggle = useRef<HTMLButtonElement>(null);
  const menuClose = useRef<HTMLButtonElement>(null);
  const menuPanel = useRef<HTMLDivElement>(null);
  const navLinks = authenticated ? customerLinks : guestLinks;
  /* eslint-disable react-hooks/set-state-in-effect -- Close the navigation drawer after a committed route change. */
  useEffect(() => {
    setMenuOpen(false);
  }, [pathname]);
  /* eslint-enable react-hooks/set-state-in-effect */
  useEffect(() => {
    if (!menuOpen) return;
    const oldOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    menuClose.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setMenuOpen(false);
        menuToggle.current?.focus();
        return;
      }
      if (event.key !== 'Tab') return;
      const focusables = Array.from(
        menuPanel.current?.querySelectorAll<HTMLElement>(
          'a[href],button:not([disabled]),input:not([disabled])'
        ) ?? []
      ).filter(element => element.getClientRects().length > 0);
      if (!focusables.length) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (!menuPanel.current?.contains(document.activeElement)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
      } else if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.body.style.overflow = oldOverflow;
    };
  }, [menuOpen]);
  const closeMenu = () => setMenuOpen(false);
  const signOut = async () => {
    if (busy) return;
    setBusy(true);
    setLogoutError('');
    closeMenu();
    try {
      await session.logout();
    } catch {
      setLogoutError(
        'The server could not confirm sign-out. Your local session was cleared, but the refresh cookie may still be active. Retry when the API is available.'
      );
    } finally {
      setBusy(false);
    }
  };
  const isActive = (href: string) =>
    href === '/' ? pathname === '/' : pathname === href || pathname.startsWith(`${href}/`);
  return (
    <>
      <header className="ss-storefront-header">
        <div className="ss-storefront-utility">
          <div className="ss-storefront-width">
            <span>SMARTSTOCK · LAOBAAN BANGLADESH LTD.</span>
            <span className="ss-storefront-utility-right">Business ordering portal</span>
          </div>
        </div>
        <div className="ss-storefront-header-main ss-storefront-width">
          <Link
            className="ss-storefront-brand"
            href="/"
            onClick={closeMenu}
            aria-label="SmartStock home"
          >
            <span className="ss-storefront-brand-mark" aria-hidden="true">
              <StorefrontIcon name="box" size={23} />
            </span>
            <span className="ss-storefront-brand-word">
              SmartStock<small>Ordering made simple</small>
            </span>
          </Link>
          <form className="ss-storefront-search" action="/products" method="GET" role="search">
            <label className="ss-visually-hidden" htmlFor="ss-header-search">
              Search products
            </label>
            <StorefrontIcon name="search" size={19} />
            <input
              id="ss-header-search"
              name="q"
              type="search"
              maxLength={100}
              placeholder="Search products or brands"
              autoComplete="off"
            />
            <button type="submit">Search</button>
          </form>
          <div className="ss-storefront-header-actions">
            <Link
              className="ss-storefront-icon-link ss-storefront-cart-link"
              href="/cart"
              aria-label={
                count === null
                  ? 'View shopping cart'
                  : `View shopping cart, ${count} distinct items`
              }
            >
              <StorefrontIcon name="bag" size={21} />
              <span>Cart</span>
              {count !== null ? (
                <span className="ss-cart-count" aria-hidden="true">
                  {count}
                </span>
              ) : null}
            </Link>
            {authenticated ? (
              <Link
                href="/addresses"
                className="ss-storefront-account"
                title={user?.full_name || 'My account'}
              >
                <StorefrontIcon name="user" size={19} />
                <span>{user?.full_name || 'My account'}</span>
              </Link>
            ) : checking ? (
              <span className="ss-storefront-session-pending" role="status">
                Checking session…
              </span>
            ) : (
              <Link className="ss-storefront-signin" href="/login">
                Sign in
              </Link>
            )}
            <button
              ref={menuToggle}
              type="button"
              className="ss-storefront-menu-toggle"
              aria-label="Open storefront navigation"
              aria-expanded={menuOpen}
              aria-controls="ss-storefront-mobile-menu"
              onClick={() => setMenuOpen(true)}
            >
              <StorefrontIcon name="menu" size={23} />
            </button>
          </div>
        </div>
        <nav className="ss-storefront-desktop-nav" aria-label="Storefront navigation">
          <div className="ss-storefront-width ss-storefront-desktop-nav-inner">
            <div className="ss-storefront-nav-links">
              {navLinks.map(link => (
                <Link
                  key={link.href}
                  href={link.href}
                  aria-current={isActive(link.href) ? 'page' : undefined}
                  className={`ss-storefront-nav-link ${isActive(link.href) ? 'is-current' : ''}`}
                >
                  {link.label}
                </Link>
              ))}
            </div>
            <div className="ss-storefront-nav-end">
              {authenticated ? (
                <button
                  type="button"
                  className="ss-storefront-signout"
                  onClick={() => void signOut()}
                  disabled={busy}
                >
                  {busy ? 'Signing out…' : 'Sign out'}
                </button>
              ) : !checking ? (
                <Link href="/register" className="ss-storefront-register">
                  Create an account <StorefrontIcon name="arrow" size={15} />
                </Link>
              ) : null}
            </div>
          </div>
        </nav>
      </header>
      {menuOpen ? (
        <button
          type="button"
          className="ss-storefront-mobile-scrim"
          aria-label="Close navigation"
          onClick={() => {
            closeMenu();
            menuToggle.current?.focus();
          }}
        />
      ) : null}
      <div
        ref={menuPanel}
        id="ss-storefront-mobile-menu"
        className={`ss-storefront-mobile-panel ${menuOpen ? 'is-open' : ''}`}
        role={menuOpen ? 'dialog' : undefined}
        aria-modal={menuOpen ? true : undefined}
        aria-label="Mobile storefront menu"
        aria-hidden={!menuOpen}
        inert={!menuOpen}
      >
        <div className="ss-storefront-mobile-head">
          <strong>Menu</strong>
          <button
            ref={menuClose}
            type="button"
            aria-label="Close navigation"
            onClick={() => {
              closeMenu();
              menuToggle.current?.focus();
            }}
          >
            <StorefrontIcon name="close" size={22} />
          </button>
        </div>
        <form className="ss-storefront-mobile-search" action="/products" method="GET" role="search">
          <label className="ss-visually-hidden" htmlFor="ss-mobile-search">
            Search products
          </label>
          <StorefrontIcon name="search" size={18} />
          <input
            id="ss-mobile-search"
            type="search"
            name="q"
            maxLength={100}
            placeholder="Search products"
          />
          <button type="submit">Go</button>
        </form>
        <nav aria-label="Mobile storefront navigation">
          {navLinks.map(link => (
            <Link
              key={link.href}
              href={link.href}
              onClick={closeMenu}
              aria-current={isActive(link.href) ? 'page' : undefined}
              className={isActive(link.href) ? 'is-current' : ''}
            >
              {link.label}
              <StorefrontIcon name="chevron" size={17} />
            </Link>
          ))}
          <Link href="/cart" onClick={closeMenu} className={isActive('/cart') ? 'is-current' : ''}>
            Shopping cart
            <StorefrontIcon name="chevron" size={17} />
          </Link>
        </nav>
        <div className="ss-storefront-mobile-account">
          {authenticated ? (
            <>
              <p>
                Signed in as <strong>{user?.full_name || 'Customer'}</strong>
              </p>
              <button onClick={() => void signOut()} disabled={busy} type="button">
                {busy ? 'Signing out…' : 'Sign out'}
              </button>
            </>
          ) : checking ? (
            <p role="status">Checking your session…</p>
          ) : (
            <div className="ss-storefront-mobile-auth">
              <Link href="/login" onClick={closeMenu}>
                Sign in
              </Link>
              <Link href="/register" onClick={closeMenu}>
                Create account
              </Link>
            </div>
          )}
        </div>
      </div>
      {logoutError ? (
        <div role="alert" className="ss-storefront-logout-error ss-storefront-width">
          {logoutError}{' '}
          <button type="button" onClick={() => void signOut()} disabled={busy}>
            Retry sign out
          </button>
        </div>
      ) : null}
    </>
  );
}
