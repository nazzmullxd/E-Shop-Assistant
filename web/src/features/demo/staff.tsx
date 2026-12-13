'use client';
import { useState } from 'react';
import {
  available,
  lineTotal,
  money,
  NEXT_STATUS,
  ROLES,
  STATUS,
  units,
  type DemoRole,
  type DemoState,
  type DemoView,
  type Product,
} from './model';
import { demoAction } from './store';
import { Badge, ConfirmButton, Empty, Field, Panel } from './shared';
type Props = { state: DemoState; go: (view: DemoView) => void };

export function DemoDashboard({ state: s, go }: Props) {
  const low = s.products.filter(p => p.active && available(s, p.id) <= p.reorderAt);
  const active = s.orders.filter(o => !['delivered', 'cancelled'].includes(o.status));
  const open = s.tickets.filter(t => t.status !== 'resolved');
  const cards =
    s.role === 'support'
      ? [
          ['Open requests', open.length, 'tickets'],
          ['Published articles', s.articles.filter(a => a.published).length, 'knowledge'],
        ]
      : s.role === 'delivery'
        ? [
            [
              'Ready for dispatch',
              s.orders.filter(o => o.status === 'ready_for_dispatch').length,
              'delivery',
            ],
            [
              'Out for delivery',
              s.orders.filter(o => o.status === 'out_for_delivery').length,
              'delivery',
            ],
          ]
        : s.role === 'inventory'
          ? [
              ['Published products', s.products.filter(p => p.active).length, 'inventory'],
              ['Low-stock products', low.length, 'inventory'],
            ]
          : [
              ['Active orders', active.length, 'fulfilment'],
              [
                'Delivered order value',
                money(
                  s.orders.filter(o => o.status === 'delivered').reduce((n, o) => n + o.total, 0)
                ),
                'fulfilment',
              ],
              ['Low-stock products', low.length, 'inventory'],
              ['Open support requests', open.length, 'tickets'],
            ];
  return (
    <>
      <div className="demo-section-heading">
        <div>
          <span className="demo-eyebrow">SAMPLE STORE · {ROLES[s.role].toUpperCase()}</span>
          <h1>Everything in view.</h1>
          <p className="demo-muted">
            A connected demonstration: changes in one workspace appear in the others.
          </p>
        </div>
        <Badge>Sample business date · {s.today}</Badge>
      </div>
      <div className="demo-stat-grid">
        {cards.map(([label, value, view]) => (
          <button className="demo-stat" key={label} onClick={() => go(view as DemoView)}>
            <span>{label}</span>
            <strong>{value}</strong>
            <small>View workspace ↗</small>
          </button>
        ))}
      </div>
      <div className="demo-two-column">
        <Panel title="Try a complete journey">
          <ol className="demo-checklist">
            <li>As Customer, add products and place a demo COD order.</li>
            <li>As Administrator, confirm and pack the order.</li>
            <li>As Delivery staff, dispatch it and complete delivery.</li>
            <li>Return to Customer and review the updated order.</li>
          </ol>
          <p className="demo-muted">No payments, parcels or emails are sent.</p>
        </Panel>
        <Panel title={s.role === 'support' ? 'Support guidance' : 'Store insights'}>
          <p>
            {s.role === 'support'
              ? 'Reply publicly to a sample request, add an internal note, then switch to Customer to compare visibility.'
              : s.role === 'delivery'
                ? 'Ready orders become available in Delivery after staff finish packing.'
                : 'Milk and bread start below their reorder levels. Receive a new batch in Inventory and ask the assistant for an updated recommendation.'}
          </p>
          {s.role !== 'delivery' && (
            <button className="demo-button demo-primary" onClick={() => go('agent')}>
              Open staff assistant
            </button>
          )}
        </Panel>
      </div>
    </>
  );
}

function ProductForm({
  state: s,
  editing,
  onSaved,
}: {
  state: DemoState;
  editing: Product | null;
  onSaved: () => void;
}) {
  return (
    <form
      key={editing?.id || 'new'}
      onSubmit={e => {
        e.preventDefault();
        const f = new FormData(e.currentTarget);
        if (
          demoAction({
            type: 'product',
            id: editing?.id,
            name: String(f.get('name')),
            sku: String(f.get('sku')).toUpperCase(),
            category: String(f.get('category')),
            price: Math.round(Number(f.get('price')) * 100),
            unit: String(f.get('unit')),
            fractional: f.get('fractional') === 'on',
          })
        ) {
          e.currentTarget.reset();
          onSaved();
        }
      }}
    >
      <Field label="Product name">
        <input name="name" required minLength={2} maxLength={100} defaultValue={editing?.name} />
      </Field>
      <div className="demo-form-row">
        <Field label="Product SKU">
          <input
            name="sku"
            required
            pattern="[A-Za-z0-9-]{2,30}"
            maxLength={30}
            defaultValue={editing?.sku}
          />
        </Field>
        <Field label="Price in BDT">
          <input
            type="number"
            name="price"
            min="0.01"
            max="1000000"
            step="0.01"
            required
            defaultValue={editing ? editing.price / 100 : undefined}
          />
        </Field>
      </div>
      <Field label="Product category">
        <select name="category" defaultValue={editing?.category || s.categories[0]}>
          {s.categories.map(c => (
            <option key={c}>{c}</option>
          ))}
        </select>
      </Field>
      <Field label="Stock unit">
        <input
          name="unit"
          placeholder="kg, bottle, pack"
          defaultValue={editing?.unit || 'pack'}
          required
          maxLength={30}
          readOnly={!!editing}
        />
      </Field>
      <label className="demo-checkbox">
        <input
          name="fractional"
          type="checkbox"
          defaultChecked={editing?.fractional}
          disabled={!!editing}
        />{' '}
        Allow fractional quantities
      </label>
      {editing?.fractional && <input type="hidden" name="fractional" value="on" />}
      <button className="demo-button demo-primary">
        {editing ? 'Save demo product' : 'Create demo product'}
      </button>
      {editing && (
        <button type="button" className="demo-button" onClick={onSaved}>
          Cancel editing
        </button>
      )}
    </form>
  );
}

export function DemoCatalog({ state: s }: Props) {
  const [editing, setEditing] = useState<Product | null>(null);
  const canEdit = ['admin', 'manager'].includes(s.role);
  return (
    <div className="demo-two-column">
      <Panel
        title="Demo catalog"
        description="Published products appear in the customer store. Saved order prices do not change when catalog prices change."
      >
        <div className="demo-table-wrap">
          <table className="demo-table">
            <thead>
              <tr>
                <th>Product</th>
                <th>Price</th>
                <th>Availability</th>
                {canEdit && <th>Actions</th>}
              </tr>
            </thead>
            <tbody>
              {s.products.map(p => (
                <tr key={p.id}>
                  <td>
                    <strong>{p.name}</strong>
                    <small>
                      {p.sku} · {p.category}
                    </small>
                  </td>
                  <td>
                    {money(p.price)}
                    <small>per {p.unit}</small>
                  </td>
                  <td>
                    <Badge tone={p.active ? 'good' : 'neutral'}>
                      {p.active ? 'Published' : 'Hidden'}
                    </Badge>
                    <small>{units(available(s, p.id))} sellable</small>
                  </td>
                  {canEdit && (
                    <td>
                      <div className="demo-actions">
                        <button className="demo-button" onClick={() => setEditing(p)}>
                          Edit {p.sku}
                        </button>
                        <button
                          className="demo-button"
                          onClick={() => demoAction({ type: 'toggle-product', productId: p.id })}
                        >
                          {p.active ? 'Hide' : 'Publish'} {p.sku}
                        </button>
                      </div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
      {canEdit ? (
        <div>
          <Panel title={editing ? 'Edit product' : 'Add a demo product'}>
            <ProductForm state={s} editing={editing} onSaved={() => setEditing(null)} />
          </Panel>
          <Panel title="Categories">
            <p>{s.categories.join(' · ')}</p>
            <form
              onSubmit={e => {
                e.preventDefault();
                if (
                  demoAction({
                    type: 'category',
                    name: String(new FormData(e.currentTarget).get('category')),
                  })
                ) {
                  e.currentTarget.reset();
                }
              }}
            >
              <Field label="New category">
                <input name="category" required minLength={2} maxLength={50} />
              </Field>
              <button className="demo-button">Add demo category</button>
            </form>
          </Panel>
        </div>
      ) : (
        <Panel title="Inventory staff access">
          <p>
            This role can inspect products and receive stock. Catalog publication and pricing
            controls belong to the Administrator and Store manager roles.
          </p>
        </Panel>
      )}
    </div>
  );
}

export function DemoInventory({ state: s }: Props) {
  const [productId, setProductId] = useState(s.products[0].id);
  const p = s.products.find(p => p.id === productId)!;
  return (
    <div className="demo-two-column">
      <Panel
        title="Stock & batches"
        description={`Sample business date: ${s.today}. Expired stock is excluded from availability. Checkout allocates the earliest eligible expiry first.`}
      >
        {s.products.map(p => (
          <details className="demo-stock-record" key={p.id} open={p.id === 2}>
            <summary>
              <span>
                <strong>{p.name}</strong>
                <small>
                  {p.sku} · Reorder at {units(p.reorderAt)} {p.unit}
                </small>
              </span>
              <Badge tone={available(s, p.id) <= p.reorderAt ? 'warning' : 'good'}>
                {units(available(s, p.id))} available
              </Badge>
            </summary>
            <div className="demo-table-wrap">
              <table className="demo-table">
                <thead>
                  <tr>
                    <th>Batch</th>
                    <th>Quantity</th>
                    <th>Best before</th>
                    <th>State</th>
                  </tr>
                </thead>
                <tbody>
                  {s.lots
                    .filter(l => l.productId === p.id)
                    .sort((a, b) => a.expiresOn.localeCompare(b.expiresOn))
                    .map(l => (
                      <tr key={l.id}>
                        <td>
                          #{l.id}
                          <small>{l.supplier}</small>
                        </td>
                        <td>
                          {units(l.quantity)} {p.unit}
                        </td>
                        <td>{l.expiresOn}</td>
                        <td>
                          <Badge tone={l.expiresOn < s.today ? 'danger' : 'good'}>
                            {l.expiresOn < s.today ? 'Expired · blocked' : 'Eligible'}
                          </Badge>
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
              {!s.lots.some(l => l.productId === p.id) && (
                <Empty>No batches yet. Receive the first sample batch.</Empty>
              )}
            </div>
          </details>
        ))}
      </Panel>
      <Panel
        title="Receive demo stock"
        description="The new batch updates catalog availability and reorder insights."
      >
        <form
          onSubmit={e => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            if (
              demoAction({
                type: 'restock',
                productId,
                quantity: Number(f.get('quantity')) * 1000,
                expiresOn: String(f.get('expiry')),
                supplier: String(f.get('supplier')),
              })
            ) {
              e.currentTarget.reset();
            }
          }}
        >
          <Field label="Stock product">
            <select value={productId} onChange={e => setProductId(Number(e.target.value))}>
              {s.products.map(p => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label={`Quantity received (${p.unit})`}>
            <input
              name="quantity"
              type="number"
              min={p.fractional ? 0.001 : 1}
              step={p.fractional ? 0.001 : 1}
              required
            />
          </Field>
          <Field label="Best-before date">
            <input name="expiry" type="date" min={s.today} defaultValue="2027-03-01" required />
          </Field>
          <Field label="Sample supplier">
            <input
              name="supplier"
              defaultValue="Demo supplier"
              required
              minLength={2}
              maxLength={80}
            />
          </Field>
          <button className="demo-button demo-primary">Receive demo stock</button>
        </form>
      </Panel>
    </div>
  );
}

export function DemoFulfilment({
  state: s,
  delivery = false,
}: {
  state: DemoState;
  delivery?: boolean;
}) {
  const orders = delivery
    ? s.orders.filter(o =>
        ['ready_for_dispatch', 'out_for_delivery', 'delivered'].includes(o.status)
      )
    : s.orders;
  return (
    <Panel
      title={delivery ? 'Demo delivery board' : 'Demo order fulfilment'}
      description={
        delivery
          ? 'Dispatch ready orders and record a sample delivery note. Nothing is shipped.'
          : 'Confirm, pack and prepare sample orders for dispatch. Stock was reserved at checkout.'
      }
    >
      {orders.length ? (
        orders.map(o => {
          const next = NEXT_STATUS[o.status];
          return (
            <article className="demo-record" key={o.id}>
              <div className="demo-record-top">
                <div>
                  <h3>
                    Order #{o.id} · {o.customer}
                  </h3>
                  <p className="demo-muted">
                    {o.address} · {o.area}
                  </p>
                </div>
                <Badge
                  tone={
                    o.status === 'delivered'
                      ? 'good'
                      : o.status === 'cancelled'
                        ? 'danger'
                        : 'warning'
                  }
                >
                  {STATUS[o.status]}
                </Badge>
              </div>
              <ul className="demo-order-lines">
                {o.lines.map(l => (
                  <li key={l.productId}>
                    <span>
                      {l.name} · {units(l.quantity)} {l.unit}
                    </span>
                    <strong>{money(lineTotal(l.price, l.quantity))}</strong>
                  </li>
                ))}
              </ul>
              <p>
                <strong>{money(o.total)} · Demo Cash on Delivery</strong>
              </p>
              {next && (
                <form
                  className="demo-inline-form"
                  onSubmit={e => {
                    e.preventDefault();
                    demoAction({
                      type: 'advance',
                      orderId: o.id,
                      note: String(new FormData(e.currentTarget).get('note') || ''),
                    });
                  }}
                >
                  {delivery && (
                    <Field label={`Delivery note for order ${o.id}`}>
                      <input
                        name="note"
                        maxLength={500}
                        placeholder="Received by sample customer"
                      />
                    </Field>
                  )}
                  <button className="demo-button demo-primary">
                    {next === 'confirmed'
                      ? 'Confirm order'
                      : next === 'processing'
                        ? 'Start packing'
                        : next === 'ready_for_dispatch'
                          ? 'Mark ready for dispatch'
                          : next === 'out_for_delivery'
                            ? 'Dispatch demo order'
                            : 'Mark demo delivered'}{' '}
                    #{o.id}
                  </button>
                  {!delivery && ['pending', 'confirmed'].includes(o.status) && (
                    <ConfirmButton
                      danger
                      onConfirm={() => demoAction({ type: 'cancel', orderId: o.id })}
                    >
                      Cancel order #{o.id}
                    </ConfirmButton>
                  )}
                </form>
              )}
              {o.deliveryNote && <p className="demo-address">Delivery note: {o.deliveryNote}</p>}
            </article>
          );
        })
      ) : (
        <Empty>
          No orders are ready for delivery. Create a customer order, then confirm and pack it in the
          staff fulfilment workspace.
        </Empty>
      )}
    </Panel>
  );
}

export function DemoKnowledge({ state: s }: Props) {
  return (
    <div className="demo-two-column">
      <Panel
        title="Store help articles"
        description="Only published guidance is shown to customers and the shopping assistant."
      >
        {s.articles.map(a => (
          <article className="demo-record" key={a.id}>
            <div className="demo-record-top">
              <h3>{a.title}</h3>
              <Badge tone={a.published ? 'good' : 'neutral'}>
                {a.published ? 'Published' : 'Staff draft'}
              </Badge>
            </div>
            <p>{a.body}</p>
            <button
              className="demo-button"
              onClick={() => demoAction({ type: 'publish', articleId: a.id })}
            >
              {a.published ? 'Unpublish' : 'Publish'} article #{a.id}
            </button>
          </article>
        ))}
      </Panel>
      <Panel title="Write a demo article">
        <form
          onSubmit={e => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            if (
              demoAction({
                type: 'article',
                title: String(f.get('title')),
                body: String(f.get('body')),
              })
            ) {
              e.currentTarget.reset();
            }
          }}
        >
          <Field label="Article title">
            <input name="title" required minLength={3} maxLength={100} />
          </Field>
          <Field label="Article text">
            <textarea name="body" required minLength={10} maxLength={2000} rows={8} />
          </Field>
          <button className="demo-button demo-primary">Save demo draft</button>
        </form>
      </Panel>
    </div>
  );
}

export function DemoTeam({ state: s }: Props) {
  return (
    <div className="demo-two-column">
      <Panel
        title="Demo staff accounts"
        description="Only the Administrator role can simulate staff invitations and account changes."
      >
        {s.team.map(member => (
          <article className="demo-record" key={member.id}>
            <div className="demo-record-top">
              <div>
                <h3>{member.name}</h3>
                <small>
                  {member.email} · {ROLES[member.role]}
                </small>
              </div>
              <Badge tone={member.status === 'active' ? 'good' : 'neutral'}>{member.status}</Badge>
            </div>
            {member.id !== 801 && (
              <ConfirmButton
                danger={member.status === 'active'}
                onConfirm={() =>
                  demoAction({
                    type: 'staff-status',
                    staffId: member.id,
                    status: member.status === 'active' ? 'disabled' : 'active',
                  })
                }
              >
                {member.status === 'invited'
                  ? 'Simulate invitation acceptance'
                  : member.status === 'active'
                    ? 'Disable demo account'
                    : 'Reactivate demo account'}
              </ConfirmButton>
            )}
          </article>
        ))}
      </Panel>
      <Panel
        title="Invite sample staff"
        description="No email is sent. Accept the simulated invitation from the account card."
      >
        <form
          onSubmit={e => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            if (
              demoAction({
                type: 'invite',
                name: String(f.get('name')),
                email: String(f.get('email')),
                role: String(f.get('role')) as DemoRole,
              })
            ) {
              e.currentTarget.reset();
            }
          }}
        >
          <Field label="Staff full name">
            <input name="name" required minLength={2} maxLength={80} />
          </Field>
          <Field label="Staff sample email">
            <input
              name="email"
              type="email"
              placeholder="new.staff@example.com"
              required
              maxLength={120}
            />
          </Field>
          <Field label="Staff role">
            <select name="role">
              {(['manager', 'inventory', 'support', 'delivery'] as DemoRole[]).map(r => (
                <option key={r} value={r}>
                  {ROLES[r]}
                </option>
              ))}
            </select>
          </Field>
          <button className="demo-button demo-primary">Create demo invitation</button>
        </form>
      </Panel>
    </div>
  );
}

export function DemoSecurity({ state: s }: Props) {
  return (
    <div className="demo-two-column">
      <Panel
        title="Sample sign-in sessions"
        description="These are sample session records, not real browser credentials."
      >
        {s.sessions.map(session => (
          <article className="demo-record" key={session.id}>
            <div className="demo-record-top">
              <h3>{session.name}</h3>
              <Badge tone={session.active ? 'good' : 'neutral'}>
                {session.current
                  ? 'Current demo tab'
                  : session.active
                    ? 'Active sample'
                    : 'Revoked'}
              </Badge>
            </div>
            {!session.current && session.active && (
              <ConfirmButton
                danger
                onConfirm={() => demoAction({ type: 'revoke-session', sessionId: session.id })}
              >
                Revoke sample session
              </ConfirmButton>
            )}
          </article>
        ))}
      </Panel>
      <Panel
        title="Demo activity"
        description="Only actions taken in this browser tab appear here."
      >
        <ol className="demo-timeline">
          {s.audit
            .filter(a => s.role === 'admin' || a.actor === s.role)
            .map(a => (
              <li key={a.id}>
                <strong>{ROLES[a.actor]}</strong>
                <span>{a.text}</span>
              </li>
            ))}
        </ol>
        <button className="demo-button" onClick={() => demoAction({ type: 'password-recovery' })}>
          Simulate password recovery
        </button>
      </Panel>
    </div>
  );
}
