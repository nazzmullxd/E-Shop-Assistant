'use client';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { ACCESS, ROLES, VIEWS, type DemoRole, type DemoView } from '@/lib/demo/model';
import { demoAction, resetDemo, useDemo } from '@/lib/demo/store';
import { DemoAccount, DemoCart, DemoHelp, DemoOrders, DemoShop, DemoSupport } from './customer';
import {
  DemoCatalog,
  DemoDashboard,
  DemoFulfilment,
  DemoInventory,
  DemoKnowledge,
  DemoSecurity,
  DemoTeam
} from './staff';
import { DemoAssistant } from './assistant';
import { Badge, Empty } from './shared';

const ICONS: Record<DemoView, string> = {
  shop: '◈',
  cart: '▣',
  orders: '▤',
  assistant: '✦',
  support: '◌',
  account: '○',
  help: '?',
  dashboard: '◫',
  catalog: '◈',
  inventory: '▦',
  fulfilment: '▤',
  delivery: '↗',
  tickets: '◌',
  knowledge: '☷',
  agent: '✦',
  team: '♧',
  security: '◇'
};

export function DemoApp({ view }: { view: DemoView }) {
  const { data: state, error, storageAvailable } = useDemo();
  const router = useRouter();
  const go = (next: DemoView) => router.push(`/demo?view=${next}`, { scroll: false });
  const props = { state, go };
  const allowed = ACCESS[state.role].includes(view);
  let content;
  if (!allowed)
    content = (
      <Empty>
        This view is outside the selected demo role.{' '}
        <button className="demo-text-button" onClick={() => go(ACCESS[state.role][0])}>
          Open my workspace
        </button>
      </Empty>
    );
  else
    switch (view) {
      case 'shop':
        content = <DemoShop {...props} />;
        break;
      case 'cart':
        content = <DemoCart {...props} />;
        break;
      case 'orders':
        content = <DemoOrders {...props} />;
        break;
      case 'support':
        content = <DemoSupport state={state} />;
        break;
      case 'account':
        content = <DemoAccount {...props} />;
        break;
      case 'help':
        content = <DemoHelp {...props} />;
        break;
      case 'dashboard':
        content = <DemoDashboard {...props} />;
        break;
      case 'catalog':
        content = <DemoCatalog {...props} />;
        break;
      case 'inventory':
        content = <DemoInventory {...props} />;
        break;
      case 'fulfilment':
        content = <DemoFulfilment state={state} />;
        break;
      case 'delivery':
        content = <DemoFulfilment state={state} delivery />;
        break;
      case 'tickets':
        content = <DemoSupport state={state} staff />;
        break;
      case 'knowledge':
        content = <DemoKnowledge {...props} />;
        break;
      case 'team':
        content = <DemoTeam {...props} />;
        break;
      case 'security':
        content = <DemoSecurity {...props} />;
        break;
      default:
        content = <DemoAssistant {...props} />;
    }
  return (
    <div className="demo-app">
      <div className="demo-top-note">
        <span>
          <strong>INTERACTIVE DEMO</strong> Sample data only. No payments, parcels or emails.
        </span>
        <span>Saved in this tab · resets independently of the real store</span>
      </div>
      <header className="demo-header">
        <Link href="/demo" className="demo-brand">
          <span className="demo-brand-mark" aria-hidden="true">
            S<span>✦</span>
          </span>
          <span>
            SmartStock<small>SHOPPING, THOUGHTFULLY CONNECTED</small>
          </span>
        </Link>
        <div className="demo-header-controls">
          <label className="demo-role-control">
            <span>Explore as</span>
            <select
              aria-label="Demo role"
              value={state.role}
              onChange={(e) => {
                const role = e.target.value as DemoRole;
                if (demoAction({ type: 'role', role })) go(ACCESS[role][0]);
              }}
            >
              {(Object.entries(ROLES) as [DemoRole, string][]).map(([value, label]) => (
                <option value={value} key={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <button
            className="demo-button"
            onClick={() => {
              if (
                window.confirm(
                  'Reset all sample data in this tab? Demo orders, chats and changes will be removed.'
                )
              ) {
                resetDemo();
                go('shop');
              }
            }}
          >
            Reset demo
          </button>
        </div>
      </header>
      <div className="demo-shell">
        <aside className="demo-sidebar">
          <span className="demo-sidebar-label">
            {state.role === 'customer' ? 'YOUR STORE' : 'STAFF WORKSPACE'}
          </span>
          <nav aria-label="Demo navigation">
            {ACCESS[state.role].map((v) => (
              <Link
                key={v}
                href={`/demo?view=${v}`}
                scroll={false}
                className={view === v ? 'demo-nav-link demo-nav-active' : 'demo-nav-link'}
                aria-current={view === v ? 'page' : undefined}
              >
                <span aria-hidden="true">{ICONS[v]}</span>
                {VIEWS[v]}
                {v === 'cart' && state.cart.length > 0 && (
                  <span className="demo-nav-count">{state.cart.length}</span>
                )}
              </Link>
            ))}
          </nav>
          <div className="demo-sidebar-footer">
            <Badge tone="good">Isolated sandbox</Badge>
            <p>No production records are connected.</p>
            <Link href="/">Return to main site ↗</Link>
          </div>
        </aside>
        <main id="main-content" className="demo-main">
          <div className="demo-breadcrumb">
            <span>{ROLES[state.role]} workspace</span>
            <span aria-hidden="true">/</span>
            <strong>{VIEWS[view]}</strong>
            <Badge>DEMO</Badge>
          </div>
          {error && (
            <div className="demo-alert demo-alert-error" role="alert">
              {error}
            </div>
          )}
          {state.notice && (
            <div className="demo-alert" role="status">
              {state.notice}
            </div>
          )}
          {!storageAvailable && (
            <div className="demo-alert" role="status">
              Browser storage is unavailable. The demo works until you reload this page.
            </div>
          )}
          {content}
          <footer className="demo-footer">
            <span>SmartStock · Interactive demonstration</span>
            <span>Simulated assistant replies · No external AI calls</span>
          </footer>
        </main>
      </div>
    </div>
  );
}
