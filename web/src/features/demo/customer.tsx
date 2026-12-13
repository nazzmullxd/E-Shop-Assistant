'use client';
import { useState, type FormEvent } from 'react';
import {
  available,
  cartTotal,
  deliveryFee,
  lineTotal,
  money,
  STATUS,
  units,
  type DemoState,
  type DemoView,
} from './model';
import { demoAction } from './store';
import { Badge, ConfirmButton, Empty, Field, Panel, ProductArt } from './shared';

type Props = { state: DemoState; go: (view: DemoView) => void };
export function DemoShop({ state: s, go }: Props) {
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('All');
  const [sort, setSort] = useState('featured');
  const [selected, setSelected] = useState<number | null>(null);
  const products = s.products
    .filter(
      p =>
        p.active &&
        (category === 'All' || p.category === category) &&
        (p.name + ' ' + p.sku).toLowerCase().includes(search.toLowerCase())
    )
    .sort((a, b) =>
      sort === 'price_asc'
        ? a.price - b.price
        : sort === 'price_desc'
          ? b.price - a.price
          : a.id - b.id
    );
  const detail = selected ? s.products.find(p => p.id === selected) : null;
  return (
    <>
      <section className="demo-hero">
        <div>
          <span className="demo-eyebrow">YOUR EVERYDAY STORE, REIMAGINED</span>
          <h1>
            Good food.
            <br />
            Smarter shopping.
          </h1>
          <p>
            Explore the sample store, build a basket, and follow an order all the way to delivery.
          </p>
          <div className="demo-actions">
            <button
              className="demo-button demo-primary"
              onClick={() =>
                document.getElementById('demo-products')?.scrollIntoView({ behavior: 'smooth' })
              }
            >
              Explore the catalog <span aria-hidden="true">↗</span>
            </button>
            <button className="demo-button" onClick={() => go('assistant')}>
              Ask the shopping assistant
            </button>
          </div>
          <div className="demo-hero-note">
            <span>✓ Realistic stock rules</span>
            <span>✓ No real payments</span>
          </div>
        </div>
        <div className="demo-hero-visual">
          <div className="demo-hero-orbit" />
          <ProductArt product={s.products[0]} />
          <ProductArt product={s.products[1]} />
          <div className="demo-floating-card">
            <span aria-hidden="true">✦</span>
            <div>
              <strong>A little help, right when you need it</strong>
              <small>Try “Breakfast ideas under ৳200”</small>
            </div>
          </div>
        </div>
      </section>
      <section id="demo-products" className="demo-catalog">
        <div className="demo-section-heading">
          <div>
            <span className="demo-eyebrow">FRESH FROM OUR SAMPLE SHELVES</span>
            <h2>Find your everyday favourites</h2>
          </div>
          <span className="demo-muted">{products.length} products</span>
        </div>
        <div className="demo-toolbar">
          <Field label="Search demo products">
            <input
              type="search"
              placeholder="Search rice, milk, oats…"
              value={search}
              onChange={e => setSearch(e.target.value)}
            />
          </Field>
          <Field label="Category">
            <select value={category} onChange={e => setCategory(e.target.value)}>
              <option>All</option>
              {s.categories.map(c => (
                <option key={c}>{c}</option>
              ))}
            </select>
          </Field>
          <Field label="Sort products">
            <select value={sort} onChange={e => setSort(e.target.value)}>
              <option value="featured">Featured</option>
              <option value="price_asc">Price: low to high</option>
              <option value="price_desc">Price: high to low</option>
            </select>
          </Field>
        </div>
        {products.length ? (
          <div className="demo-product-grid">
            {products.map(p => {
              const stock = available(s, p.id);
              const inCart = s.cart.find(l => l.productId === p.id)?.quantity || 0;
              return (
                <article className="demo-product" key={p.id}>
                  <button
                    className="demo-art-button"
                    onClick={() => setSelected(p.id)}
                    aria-label={`View ${p.name}`}
                  >
                    <ProductArt product={p} />
                  </button>
                  <div className="demo-product-body">
                    <span className="demo-eyebrow">{p.category}</span>
                    <h3>
                      <button className="demo-text-button" onClick={() => setSelected(p.id)}>
                        {p.name}
                      </button>
                    </h3>
                    <p className="demo-price">
                      {money(p.price)} <small>/ {p.unit}</small>
                    </p>
                    <div className="demo-product-stock">
                      <Badge tone={stock > p.reorderAt ? 'good' : stock ? 'warning' : 'danger'}>
                        {stock ? `${units(stock)} available` : 'Out of stock'}
                      </Badge>
                    </div>
                    <button
                      className="demo-button demo-primary"
                      disabled={inCart + 1000 > stock}
                      onClick={() =>
                        demoAction({ type: 'cart', productId: p.id, quantity: inCart + 1000 })
                      }
                    >
                      {inCart ? `Add another · ${units(inCart)} in cart` : 'Add to demo cart'}
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
        ) : (
          <Empty>No sample products match this search. Try another category or search.</Empty>
        )}
      </section>
      {detail && (
        <section className="demo-detail" aria-label="Selected product details">
          <Panel
            title={detail.name}
            description={detail.description}
            action={
              <button className="demo-button" onClick={() => setSelected(null)}>
                Close details
              </button>
            }
          >
            <div className="demo-detail-grid">
              <ProductArt product={detail} />
              <div>
                <p>
                  {money(detail.price)} / {detail.unit}
                </p>
                <p>
                  {units(available(s, detail.id))} {detail.unit} available.{' '}
                  {detail.fractional
                    ? 'Fractional quantities are supported.'
                    : 'Choose whole packs only.'}
                </p>
                <form
                  onSubmit={e => {
                    e.preventDefault();
                    const q =
                      Number(new FormData(e.currentTarget).get('quantity')) * 1000 +
                      (s.cart.find(l => l.productId === detail.id)?.quantity || 0);
                    demoAction({ type: 'cart', productId: detail.id, quantity: q });
                  }}
                >
                  <Field label="Quantity to add">
                    <input
                      name="quantity"
                      type="number"
                      min={detail.fractional ? 0.001 : 1}
                      step={detail.fractional ? 0.001 : 1}
                      defaultValue="1"
                      required
                    />
                  </Field>
                  <button className="demo-button demo-primary">Add selected quantity</button>
                </form>
                <small className="demo-muted">
                  Batch expiry is checked again at demo checkout.
                </small>
              </div>
            </div>
          </Panel>
        </section>
      )}
    </>
  );
}

export function DemoCart({ state: s, go }: Props) {
  const [addressId, setAddressId] = useState(s.addresses[0]?.id || 0);
  const address = s.addresses.find(a => a.id === addressId);
  const subtotal = cartTotal(s);
  const fee = address ? deliveryFee(address.area) : 0;
  return (
    <div className="demo-two-column">
      <Panel
        title="Your demo basket"
        description="Changing quantities updates the order summary immediately."
      >
        {s.cart.length ? (
          s.cart.map(line => {
            const p = s.products.find(p => p.id === line.productId)!;
            return (
              <article className="demo-cart-line" key={p.id}>
                <ProductArt product={p} />
                <div>
                  <h3>{p.name}</h3>
                  <small>
                    {money(p.price)} / {p.unit}
                  </small>
                  <form
                    key={line.quantity}
                    onSubmit={e => {
                      e.preventDefault();
                      demoAction({
                        type: 'cart',
                        productId: p.id,
                        quantity: Number(new FormData(e.currentTarget).get('quantity')) * 1000,
                      });
                    }}
                  >
                    <Field label={`Quantity for ${p.name}`}>
                      <input
                        name="quantity"
                        type="number"
                        min={p.fractional ? 0.001 : 1}
                        step={p.fractional ? 0.001 : 1}
                        defaultValue={line.quantity / 1000}
                        required
                      />
                    </Field>
                    <button className="demo-button" aria-label={`Update quantity for ${p.name}`}>
                      Update quantity
                    </button>
                  </form>
                  <button
                    className="demo-text-button"
                    onClick={() => demoAction({ type: 'cart', productId: p.id, quantity: 0 })}
                  >
                    Remove {p.name}
                  </button>
                </div>
                <strong>{money(lineTotal(p.price, line.quantity))}</strong>
              </article>
            );
          })
        ) : (
          <Empty>
            Your demo basket is empty.{' '}
            <button className="demo-text-button" onClick={() => go('shop')}>
              Browse products
            </button>
          </Empty>
        )}
      </Panel>
      <Panel
        title="Demo checkout"
        description="Cash on Delivery is simulated. Nothing is charged or shipped."
      >
        <Field label="Delivery address">
          <select value={addressId} onChange={e => setAddressId(Number(e.target.value))}>
            {s.addresses.map(a => (
              <option key={a.id} value={a.id}>
                {a.label} · {a.area}
              </option>
            ))}
          </select>
        </Field>
        {address && <p className="demo-address">{address.address}</p>}
        <button className="demo-text-button" onClick={() => go('account')}>
          Manage sample addresses
        </button>
        <dl className="demo-totals">
          <div>
            <dt>Products</dt>
            <dd>{money(subtotal)}</dd>
          </div>
          <div>
            <dt>Delivery</dt>
            <dd>{money(fee)}</dd>
          </div>
          <div className="demo-total">
            <dt>Total</dt>
            <dd>{money(subtotal + fee)}</dd>
          </div>
        </dl>
        <p>
          <Badge tone="good">Cash on Delivery · simulated</Badge>
        </p>
        <button
          className="demo-button demo-primary demo-full"
          disabled={!s.cart.length || !address}
          onClick={() => {
            if (demoAction({ type: 'checkout', addressId })) go('orders');
          }}
        >
          Place demo order
        </button>
        <p className="demo-muted">
          Checkout allocates eligible batches by earliest expiry. No production API is called.
        </p>
      </Panel>
    </div>
  );
}

export function DemoOrders({ state: s, go }: Props) {
  return (
    <Panel
      title="Your demo orders"
      description="Switch to a staff role to progress an order, then return here to see the updated tracking."
    >
      {s.orders
        .filter(o => o.customerId === 1)
        .map(o => (
          <article className="demo-record" key={o.id}>
            <div className="demo-record-top">
              <div>
                <span className="demo-eyebrow">DEMO ORDER</span>
                <h3>#{o.id}</h3>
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
            <div className="demo-order-footer">
              <p>
                {o.address} · {o.area}
                <br />
                <strong>{money(o.total)} including delivery · Demo COD</strong>
              </p>
              <div className="demo-actions">
                {['pending', 'confirmed'].includes(o.status) && (
                  <ConfirmButton
                    danger
                    onConfirm={() => demoAction({ type: 'cancel', orderId: o.id })}
                  >
                    Cancel demo order
                  </ConfirmButton>
                )}
                <button className="demo-button" onClick={() => go('support')}>
                  Get support
                </button>
              </div>
            </div>
            <ol className="demo-timeline">
              {o.history.map((h, i) => (
                <li key={i}>
                  <strong>{STATUS[h.status]}</strong>
                  <span>{h.note}</span>
                </li>
              ))}
            </ol>
          </article>
        ))}
    </Panel>
  );
}

export function DemoHelp({ state: s }: Props) {
  return (
    <Panel
      title="Help centre"
      description="Published sample guidance is also used by the demo shopping assistant."
    >
      {s.articles
        .filter(a => a.published)
        .map(a => (
          <details className="demo-faq" key={a.id}>
            <summary>{a.title}</summary>
            <p>{a.body}</p>
          </details>
        ))}
    </Panel>
  );
}

export function DemoAccount({ state: s }: Props) {
  function saveProfile(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    demoAction({
      type: 'profile',
      name: String(f.get('name')),
      email: String(f.get('email')),
      phone: String(f.get('phone')),
    });
  }
  return (
    <div className="demo-two-column">
      <div>
        <Panel
          title="Sample customer profile"
          description="Use sample details only. This is not a real customer account."
        >
          <form key={`${s.profile.name}-${s.profile.email}`} onSubmit={saveProfile}>
            <Field label="Full name">
              <input name="name" defaultValue={s.profile.name} required maxLength={80} />
            </Field>
            <Field label="Sample email">
              <input
                name="email"
                type="email"
                defaultValue={s.profile.email}
                required
                maxLength={120}
              />
            </Field>
            <Field label="Sample phone">
              <input name="phone" defaultValue={s.profile.phone} required maxLength={25} />
            </Field>
            <button className="demo-button demo-primary">Save demo profile</button>
          </form>
          <div className="demo-actions demo-gap-top">
            <Badge tone={s.profile.verified ? 'good' : 'warning'}>
              {s.profile.verified ? 'Email verified in demo' : 'Verification pending'}
            </Badge>
            {!s.profile.verified && (
              <button className="demo-button" onClick={() => demoAction({ type: 'verify-email' })}>
                Simulate email verification
              </button>
            )}
            <button
              className="demo-button"
              onClick={() => demoAction({ type: 'password-recovery' })}
            >
              Simulate password recovery
            </button>
          </div>
        </Panel>
        <Panel title="Sample addresses">
          {s.addresses.map(a => (
            <p className="demo-address" key={a.id}>
              <strong>
                {a.label} · {a.area}
              </strong>
              <br />
              {a.address}
            </p>
          ))}
        </Panel>
      </div>
      <Panel
        title="Add a demo address"
        description="The delivery area changes the fee at checkout."
      >
        <form
          onSubmit={e => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            if (
              demoAction({
                type: 'address',
                label: String(f.get('label')),
                address: String(f.get('address')),
                area: String(f.get('area')),
              })
            ) {
              e.currentTarget.reset();
            }
          }}
        >
          <Field label="Address label">
            <input name="label" placeholder="Sample office" required minLength={2} maxLength={40} />
          </Field>
          <Field label="Street address">
            <textarea
              name="address"
              placeholder="A fictional delivery address"
              required
              minLength={8}
              maxLength={180}
            />
          </Field>
          <Field label="Delivery area">
            <select name="area">
              <option>Dhaka</option>
              <option>Outside Dhaka</option>
            </select>
          </Field>
          <button className="demo-button demo-primary">Save demo address</button>
        </form>
      </Panel>
    </div>
  );
}

export function DemoSupport({ state: s, staff = false }: { state: DemoState; staff?: boolean }) {
  const tickets = staff ? s.tickets : s.tickets.filter(t => t.customerId === 1);
  return (
    <div className="demo-two-column">
      <Panel
        title={staff ? 'Support requests' : 'Your support requests'}
        description={
          staff
            ? 'Public replies appear in the customer view. Internal notes stay in the staff workspace.'
            : 'Open a sample request and switch to Support staff to reply.'
        }
      >
        {tickets.length ? (
          tickets.map(t => (
            <article className="demo-record" key={t.id}>
              <div className="demo-record-top">
                <h3>
                  #{t.id} · {t.subject}
                </h3>
                <Badge tone={t.status === 'resolved' ? 'good' : 'warning'}>
                  {t.status.replace('_', ' ')}
                </Badge>
              </div>
              <div className="demo-message-list">
                {t.messages
                  .filter(m => staff || !m.internal)
                  .map((m, i) => (
                    <div
                      className={
                        m.internal ? 'demo-support-message demo-internal' : 'demo-support-message'
                      }
                      key={i}
                    >
                      <strong>
                        {m.by}
                        {m.internal ? ' · Internal staff note' : ''}
                      </strong>
                      <p>{m.text}</p>
                    </div>
                  ))}
              </div>
              <form
                onSubmit={e => {
                  e.preventDefault();
                  const f = new FormData(e.currentTarget);
                  if (
                    demoAction({
                      type: 'reply',
                      ticketId: t.id,
                      text: String(f.get('message')),
                      internal: staff && f.get('internal') === 'on',
                    })
                  ) {
                    e.currentTarget.reset();
                  }
                }}
              >
                <Field label={`Reply to request ${t.id}`}>
                  <textarea name="message" required maxLength={1500} />
                </Field>
                {staff && (
                  <label className="demo-checkbox">
                    <input type="checkbox" name="internal" /> Internal staff note
                  </label>
                )}
                <div className="demo-actions">
                  <button className="demo-button demo-primary">Add demo reply</button>
                  {staff && t.status !== 'resolved' && (
                    <button
                      type="button"
                      className="demo-button"
                      onClick={() =>
                        demoAction({ type: 'ticket-status', ticketId: t.id, status: 'resolved' })
                      }
                    >
                      Resolve request
                    </button>
                  )}
                  {staff && t.status === 'open' && (
                    <button
                      type="button"
                      className="demo-button"
                      onClick={() =>
                        demoAction({ type: 'ticket-status', ticketId: t.id, status: 'in_progress' })
                      }
                    >
                      Start working
                    </button>
                  )}
                </div>
              </form>
            </article>
          ))
        ) : (
          <Empty>No sample support requests.</Empty>
        )}
      </Panel>
      {staff ? (
        <Panel title="Support workspace">
          <p>
            Try an internal note, a public reply, and a status change. Switch back to Customer to
            confirm that internal notes stay hidden.
          </p>
          <p>
            Published help articles appear in the customer help centre. The Support staff assistant
            can read tickets and guidance, but cannot access inventory or sales tools.
          </p>
        </Panel>
      ) : (
        <Panel title="Open a demo request">
          <form
            onSubmit={e => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              if (
                demoAction({
                  type: 'ticket',
                  subject: String(f.get('subject')),
                  text: String(f.get('message')),
                })
              ) {
                e.currentTarget.reset();
              }
            }}
          >
            <Field label="Request subject">
              <input name="subject" required minLength={3} maxLength={120} />
            </Field>
            <Field label="Support message">
              <textarea name="message" required minLength={3} maxLength={1500} />
            </Field>
            <button className="demo-button demo-primary">Open demo request</button>
          </form>
        </Panel>
      )}
    </div>
  );
}
