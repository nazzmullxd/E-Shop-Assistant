/** Isolated demonstration domain. Money uses paisa; stock uses thousandths of a unit. */
export type DemoRole = 'customer' | 'admin' | 'manager' | 'inventory' | 'support' | 'delivery';
export type DemoView =
  | 'shop'
  | 'cart'
  | 'orders'
  | 'assistant'
  | 'support'
  | 'account'
  | 'help'
  | 'dashboard'
  | 'catalog'
  | 'inventory'
  | 'fulfilment'
  | 'delivery'
  | 'tickets'
  | 'knowledge'
  | 'agent'
  | 'team'
  | 'security';
export type OrderStatus =
  | 'pending'
  | 'confirmed'
  | 'processing'
  | 'ready_for_dispatch'
  | 'out_for_delivery'
  | 'delivered'
  | 'cancelled';
export const ROLES: Record<DemoRole, string> = {
  customer: 'Customer',
  admin: 'Administrator',
  manager: 'Store manager',
  inventory: 'Inventory staff',
  support: 'Support staff',
  delivery: 'Delivery staff',
};
export const VIEWS: Record<DemoView, string> = {
  shop: 'Shop',
  cart: 'Cart & checkout',
  orders: 'My orders',
  assistant: 'Shopping assistant',
  support: 'My support',
  account: 'My account',
  help: 'Help centre',
  dashboard: 'Overview',
  catalog: 'Catalog',
  inventory: 'Inventory',
  fulfilment: 'Order fulfilment',
  delivery: 'Delivery',
  tickets: 'Support desk',
  knowledge: 'Help articles',
  agent: 'Staff assistant',
  team: 'Staff accounts',
  security: 'Sessions & audit',
};
export const ACCESS: Record<DemoRole, DemoView[]> = {
  customer: ['shop', 'cart', 'orders', 'assistant', 'support', 'account', 'security', 'help'],
  admin: [
    'dashboard',
    'catalog',
    'inventory',
    'fulfilment',
    'delivery',
    'tickets',
    'knowledge',
    'agent',
    'team',
    'security',
  ],
  manager: [
    'dashboard',
    'catalog',
    'inventory',
    'fulfilment',
    'delivery',
    'tickets',
    'knowledge',
    'agent',
    'security',
  ],
  inventory: ['dashboard', 'inventory', 'catalog', 'agent', 'security'],
  support: ['dashboard', 'tickets', 'knowledge', 'agent', 'security'],
  delivery: ['dashboard', 'delivery', 'security'],
};
export const STATUS: Record<OrderStatus, string> = {
  pending: 'Pending confirmation',
  confirmed: 'Confirmed',
  processing: 'Packing',
  ready_for_dispatch: 'Ready for dispatch',
  out_for_delivery: 'Out for delivery',
  delivered: 'Delivered',
  cancelled: 'Cancelled',
};
export const NEXT_STATUS: Partial<Record<OrderStatus, OrderStatus>> = {
  pending: 'confirmed',
  confirmed: 'processing',
  processing: 'ready_for_dispatch',
  ready_for_dispatch: 'out_for_delivery',
  out_for_delivery: 'delivered',
};
export type Product = {
  id: number;
  name: string;
  sku: string;
  category: string;
  unit: string;
  price: number;
  fractional: boolean;
  active: boolean;
  reorderAt: number;
  art: string;
  color: string;
  description: string;
};
export type Lot = {
  id: number;
  productId: number;
  quantity: number;
  expiresOn: string;
  supplier: string;
};
export type CartLine = { productId: number; quantity: number };
export type OrderLine = CartLine & {
  name: string;
  unit: string;
  price: number;
  allocations: { lotId: number; quantity: number }[];
};
export type Order = {
  id: number;
  customerId: number;
  customer: string;
  status: OrderStatus;
  lines: OrderLine[];
  subtotal: number;
  deliveryFee: number;
  total: number;
  address: string;
  area: string;
  history: { status: OrderStatus; note: string }[];
  deliveryNote: string;
};
export type Ticket = {
  id: number;
  customerId: number;
  subject: string;
  status: 'open' | 'in_progress' | 'resolved';
  messages: { by: string; text: string; internal: boolean }[];
};
export type Article = { id: number; title: string; body: string; published: boolean };
export type Message = {
  id: number;
  by: 'user' | 'assistant';
  text: string;
  sources: { label: string; view: DemoView }[];
};
export type DemoState = {
  version: 1;
  role: DemoRole;
  today: string;
  nextId: number;
  products: Product[];
  lots: Lot[];
  cart: CartLine[];
  orders: Order[];
  tickets: Ticket[];
  articles: Article[];
  categories: string[];
  profile: { name: string; email: string; phone: string; verified: boolean };
  addresses: { id: number; label: string; address: string; area: string }[];
  team: {
    id: number;
    name: string;
    email: string;
    role: DemoRole;
    status: 'active' | 'invited' | 'disabled';
  }[];
  sessions: { id: number; name: string; current: boolean; active: boolean }[];
  audit: { id: number; actor: DemoRole; text: string }[];
  chats: Partial<Record<DemoRole, Message[]>>;
  notice: string;
};
export type DemoAction =
  | { type: 'role'; role: DemoRole }
  | { type: 'cart'; productId: number; quantity: number }
  | { type: 'checkout'; addressId: number }
  | { type: 'cancel'; orderId: number }
  | { type: 'advance'; orderId: number; note?: string }
  | {
      type: 'product';
      id?: number;
      name: string;
      sku: string;
      category: string;
      price: number;
      unit: string;
      fractional: boolean;
    }
  | { type: 'toggle-product'; productId: number }
  | { type: 'category'; name: string }
  | { type: 'restock'; productId: number; quantity: number; expiresOn: string; supplier: string }
  | { type: 'ticket'; subject: string; text: string }
  | { type: 'reply'; ticketId: number; text: string; internal: boolean }
  | { type: 'ticket-status'; ticketId: number; status: Ticket['status'] }
  | { type: 'article'; id?: number; title: string; body: string }
  | { type: 'publish'; articleId: number }
  | { type: 'profile'; name: string; email: string; phone: string }
  | { type: 'verify-email' }
  | { type: 'password-recovery' }
  | { type: 'address'; label: string; address: string; area: string }
  | { type: 'invite'; name: string; email: string; role: DemoRole }
  | { type: 'staff-status'; staffId: number; status: 'active' | 'disabled' }
  | { type: 'revoke-session'; sessionId: number }
  | { type: 'chat'; text: string };

export class DemoError extends Error {}
function ensure(ok: unknown, message: string): asserts ok {
  if (!ok) throw new DemoError(message);
}
function text(value: unknown, min = 1, max = 1200): value is string {
  return typeof value === 'string' && value.trim().length >= min && value.trim().length <= max;
}
function integer(value: unknown, min = 0, max = 100_000_000): value is number {
  return Number.isSafeInteger(value) && Number(value) >= min && Number(value) <= max;
}
function permitted(s: DemoState, roles: DemoRole[]) {
  ensure(roles.includes(s.role), 'This demo role does not have permission for that action.');
}
function audit(s: DemoState, message: string) {
  s.audit.unshift({ id: s.nextId++, actor: s.role, text: message });
  s.audit = s.audit.slice(0, 100);
}
function product(s: DemoState, productId: number) {
  const p = s.products.find(p => p.id === productId);
  ensure(p, 'Product not found.');
  return p;
}
function quantity(p: Product, q: unknown, allowZero = false) {
  ensure(
    integer(q, allowZero ? 0 : 1, 1_000_000) && (p.fractional || Number(q) % 1000 === 0),
    'Choose a valid quantity for this unit.'
  );
}
export const money = (paisa: number) =>
  new Intl.NumberFormat('en-BD', {
    style: 'currency',
    currency: 'BDT',
    maximumFractionDigits: 2,
  }).format(paisa / 100);
export const units = (quantity: number) =>
  new Intl.NumberFormat('en-BD', { maximumFractionDigits: 3 }).format(quantity / 1000);
export function available(s: DemoState, productId: number) {
  return s.lots
    .filter(l => l.productId === productId && l.expiresOn >= s.today)
    .reduce((sum, l) => sum + l.quantity, 0);
}
export function lineTotal(price: number, quantity: number) {
  return Math.round((price * quantity) / 1000);
}
export function cartTotal(s: DemoState) {
  return s.cart.reduce((sum, l) => sum + lineTotal(product(s, l.productId).price, l.quantity), 0);
}
export function deliveryFee(area: string) {
  return area === 'Dhaka' ? 4000 : 8000;
}

export function createDemoState(): DemoState {
  return {
    version: 1,
    role: 'customer',
    today: '2026-12-08',
    nextId: 2000,
    notice: '',
    categories: ['Grains', 'Fresh produce', 'Dairy', 'Pantry', 'Bakery'],
    products: [
      {
        id: 1,
        name: 'Premium miniket rice',
        sku: 'RICE-01',
        category: 'Grains',
        unit: 'kg',
        price: 7800,
        fractional: true,
        active: true,
        reorderAt: 10000,
        art: 'grain',
        color: '#f1deb3',
        description: 'A pantry staple for everyday meals. Sold by weight.',
      },
      {
        id: 2,
        name: 'Fresh whole milk',
        sku: 'MILK-01',
        category: 'Dairy',
        unit: '1 L bottle',
        price: 9500,
        fractional: false,
        active: true,
        reorderAt: 8000,
        art: 'bottle',
        color: '#d7e6fa',
        description:
          'Keep refrigerated. Expiry-aware allocation selects the earliest suitable batch.',
      },
      {
        id: 3,
        name: 'Rolled oats',
        sku: 'OATS-01',
        category: 'Grains',
        unit: '500 g pack',
        price: 19500,
        fractional: false,
        active: true,
        reorderAt: 5000,
        art: 'box',
        color: '#e6d2b9',
        description: 'Wholegrain oats for breakfast bowls and baking.',
      },
      {
        id: 4,
        name: 'Red lentils',
        sku: 'DAL-01',
        category: 'Pantry',
        unit: 'kg',
        price: 13500,
        fractional: true,
        active: true,
        reorderAt: 10000,
        art: 'grain',
        color: '#f4baa0',
        description: 'Versatile lentils for a warm, everyday dal.',
      },
      {
        id: 5,
        name: 'Fresh tomatoes',
        sku: 'TOM-01',
        category: 'Fresh produce',
        unit: 'kg',
        price: 9000,
        fractional: true,
        active: true,
        reorderAt: 6000,
        art: 'tomato',
        color: '#e8c8bd',
        description: 'Sample fresh produce, available in fractional quantities.',
      },
      {
        id: 6,
        name: 'Whole wheat bread',
        sku: 'BRD-01',
        category: 'Bakery',
        unit: 'loaf',
        price: 8500,
        fractional: false,
        active: true,
        reorderAt: 4000,
        art: 'bread',
        color: '#ecd9c2',
        description: 'A soft whole wheat loaf for sandwiches and toast.',
      },
      {
        id: 7,
        name: 'Sunflower oil',
        sku: 'OIL-01',
        category: 'Pantry',
        unit: '1 L bottle',
        price: 18500,
        fractional: false,
        active: true,
        reorderAt: 5000,
        art: 'bottle',
        color: '#f4e7ad',
        description: 'A light cooking oil for the sample pantry.',
      },
      {
        id: 8,
        name: 'Farm eggs',
        sku: 'EGG-01',
        category: 'Dairy',
        unit: '6 egg box',
        price: 7800,
        fractional: false,
        active: true,
        reorderAt: 5000,
        art: 'eggs',
        color: '#e3dcc8',
        description: 'A pack of six sample farm eggs.',
      },
    ],
    lots: [
      {
        id: 101,
        productId: 1,
        quantity: 48000,
        expiresOn: '2027-08-01',
        supplier: 'Green Harvest',
      },
      { id: 102, productId: 2, quantity: 4000, expiresOn: '2026-12-10', supplier: 'Dairy Valley' },
      { id: 103, productId: 2, quantity: 3000, expiresOn: '2026-12-14', supplier: 'Dairy Valley' },
      { id: 104, productId: 2, quantity: 2000, expiresOn: '2026-12-05', supplier: 'Dairy Valley' },
      {
        id: 105,
        productId: 3,
        quantity: 18000,
        expiresOn: '2027-05-01',
        supplier: 'Morning Foods',
      },
      {
        id: 106,
        productId: 4,
        quantity: 24000,
        expiresOn: '2027-07-01',
        supplier: 'Green Harvest',
      },
      { id: 107, productId: 5, quantity: 12000, expiresOn: '2026-12-12', supplier: 'City Farm' },
      { id: 108, productId: 6, quantity: 3000, expiresOn: '2026-12-11', supplier: 'Daily Bake' },
      { id: 109, productId: 7, quantity: 16000, expiresOn: '2027-10-01', supplier: 'Sun Pantry' },
      { id: 110, productId: 8, quantity: 11000, expiresOn: '2026-12-20', supplier: 'City Farm' },
    ],
    cart: [],
    orders: [
      {
        id: 1002,
        customerId: 1,
        customer: 'Ayesha Rahman',
        status: 'pending',
        lines: [
          {
            productId: 1,
            name: 'Premium miniket rice',
            unit: 'kg',
            price: 7800,
            quantity: 2000,
            allocations: [{ lotId: 101, quantity: 2000 }],
          },
        ],
        subtotal: 15600,
        deliveryFee: 4000,
        total: 19600,
        address: 'House 12, Road 4, Dhanmondi',
        area: 'Dhaka',
        history: [{ status: 'pending', note: 'Sample order placed with Cash on Delivery.' }],
        deliveryNote: '',
      },
      {
        id: 1001,
        customerId: 2,
        customer: 'Rafiq Hasan',
        status: 'delivered',
        lines: [
          {
            productId: 3,
            name: 'Rolled oats',
            unit: '500 g pack',
            price: 19500,
            quantity: 2000,
            allocations: [],
          },
        ],
        subtotal: 39000,
        deliveryFee: 4000,
        total: 43000,
        address: 'Sample address, Mirpur',
        area: 'Dhaka',
        history: [{ status: 'delivered', note: 'Sample delivery completed.' }],
        deliveryNote: 'Received by sample customer.',
      },
    ],
    tickets: [
      {
        id: 501,
        customerId: 1,
        subject: 'When will my rice order arrive?',
        status: 'open',
        messages: [
          {
            by: 'Ayesha Rahman',
            text: 'Please check the status of demo order #1002.',
            internal: false,
          },
        ],
      },
      {
        id: 502,
        customerId: 2,
        subject: 'Where can I find the return policy?',
        status: 'in_progress',
        messages: [
          { by: 'Rafiq Hasan', text: 'I would like to read the return policy.', internal: false },
          {
            by: 'Support staff',
            text: 'Check the published return guidance before replying.',
            internal: true,
          },
        ],
      },
    ],
    articles: [
      {
        id: 601,
        title: 'Delivery and order tracking',
        body: 'Dhaka delivery costs ৳40. Other supported areas cost ৳80. A confirmed demo order moves through packing, dispatch and delivery. This demonstration does not send a parcel.',
        published: true,
      },
      {
        id: 602,
        title: 'Cash on Delivery',
        body: 'Choose Cash on Delivery at checkout. All demo orders are simulations; no payment is collected. In a real store, payment is collected when the order is delivered.',
        published: true,
      },
      {
        id: 603,
        title: 'Returns and cancellations',
        body: 'A pending or confirmed demo order can be cancelled from My orders. Its reserved stock is restored. For a packed or delivered order, open a support request. No real refund is issued here.',
        published: true,
      },
      {
        id: 604,
        title: 'Cold-chain handling',
        body: 'Keep dairy chilled and check the expiry date. This draft is visible to staff only.',
        published: false,
      },
    ],
    profile: {
      name: 'Ayesha Rahman',
      email: 'ayesha@example.com',
      phone: '01700000000',
      verified: true,
    },
    addresses: [{ id: 701, label: 'Home', address: 'House 12, Road 4, Dhanmondi', area: 'Dhaka' }],
    team: [
      {
        id: 801,
        name: 'Demo Administrator',
        email: 'admin@example.com',
        role: 'admin',
        status: 'active',
      },
      {
        id: 802,
        name: 'Nadia Islam',
        email: 'nadia@example.com',
        role: 'support',
        status: 'active',
      },
      {
        id: 803,
        name: 'Karim Ahmed',
        email: 'karim@example.com',
        role: 'inventory',
        status: 'active',
      },
    ],
    sessions: [
      { id: 901, name: 'This demo tab', current: true, active: true },
      { id: 902, name: 'Sample mobile session', current: false, active: true },
    ],
    audit: [
      {
        id: 999,
        actor: 'admin',
        text: 'Sample store prepared. No production records are connected.',
      },
    ],
    chats: {},
  };
}

export function applyDemoAction(state: DemoState, a: DemoAction): DemoState {
  ensure(a && typeof a === 'object' && typeof a.type === 'string', 'Invalid demo action.');
  const s = structuredClone(state);
  s.notice = '';
  switch (a.type) {
    case 'role':
      ensure(Object.hasOwn(ROLES, a.role), 'Unknown demo role.');
      s.role = a.role;
      s.notice = `Exploring as ${ROLES[a.role]}.`;
      break;
    case 'cart': {
      permitted(s, ['customer']);
      const p = product(s, a.productId);
      quantity(p, a.quantity, true);
      ensure(
        a.quantity === 0 || (p.active && a.quantity <= available(s, p.id)),
        'That quantity is not currently available.'
      );
      s.cart = s.cart.filter(l => l.productId !== p.id);
      if (a.quantity) s.cart.push({ productId: p.id, quantity: a.quantity });
      s.notice = a.quantity ? 'Demo cart updated.' : 'Item removed from demo cart.';
      break;
    }
    case 'checkout': {
      permitted(s, ['customer']);
      ensure(s.cart.length, 'Add a product before checking out.');
      const address = s.addresses.find(x => x.id === a.addressId);
      ensure(address, 'Choose a saved delivery address.');
      const lines: OrderLine[] = s.cart.map(item => {
        const p = product(s, item.productId);
        quantity(p, item.quantity);
        ensure(
          p.active && available(s, p.id) >= item.quantity,
          `${p.name} is no longer available in that quantity.`
        );
        let remaining = item.quantity;
        const allocations: { lotId: number; quantity: number }[] = [];
        for (const lot of s.lots
          .filter(l => l.productId === p.id && l.expiresOn >= s.today)
          .sort((x, y) => x.expiresOn.localeCompare(y.expiresOn) || x.id - y.id)) {
          const taken = Math.min(lot.quantity, remaining);
          if (taken) {
            lot.quantity -= taken;
            remaining -= taken;
            allocations.push({ lotId: lot.id, quantity: taken });
          }
        }
        ensure(remaining === 0, 'Stock allocation could not be completed.');
        return { ...item, name: p.name, unit: p.unit, price: p.price, allocations };
      });
      const subtotal = lines.reduce((sum, l) => sum + lineTotal(l.price, l.quantity), 0);
      const fee = deliveryFee(address.area);
      const order: Order = {
        id: s.nextId++,
        customerId: 1,
        customer: s.profile.name,
        status: 'pending',
        lines,
        subtotal,
        deliveryFee: fee,
        total: subtotal + fee,
        address: address.address,
        area: address.area,
        history: [
          { status: 'pending', note: 'Demo COD order placed. No payment or parcel is created.' },
        ],
        deliveryNote: '',
      };
      s.orders.unshift(order);
      s.cart = [];
      s.notice = `Demo order #${order.id} placed. No real payment was made.`;
      audit(s, `Demo order #${order.id} reserved stock.`);
      break;
    }
    case 'cancel': {
      permitted(s, ['customer', 'admin', 'manager']);
      const o = s.orders.find(x => x.id === a.orderId);
      ensure(o && (s.role !== 'customer' || o.customerId === 1), 'Order not found.');
      ensure(
        ['pending', 'confirmed'].includes(o.status),
        'Only pending or confirmed orders can be cancelled here.'
      );
      for (const line of o.lines) {
        for (const allocation of line.allocations) {
          const lot = s.lots.find(l => l.id === allocation.lotId);
          ensure(lot, 'Reserved batch not found.');
          lot.quantity += allocation.quantity;
        }
      }
      o.status = 'cancelled';
      o.history.push({
        status: 'cancelled',
        note: 'Cancelled in the demo; reserved stock restored.',
      });
      audit(s, `Cancelled demo order #${o.id}.`);
      s.notice = 'Demo order cancelled and stock restored.';
      break;
    }
    case 'advance': {
      permitted(s, ['admin', 'manager', 'delivery']);
      const o = s.orders.find(x => x.id === a.orderId);
      ensure(o, 'Order not found.');
      const next = NEXT_STATUS[o.status];
      ensure(next, 'This order has no next fulfilment step.');
      if (s.role === 'delivery') {
        ensure(
          ['ready_for_dispatch', 'out_for_delivery'].includes(o.status),
          'Delivery staff can only dispatch or complete ready orders.'
        );
      }
      ensure(
        a.note === undefined || text(a.note, 0, 500),
        'Delivery note must be at most 500 characters.'
      );
      o.status = next;
      if (a.note?.trim()) o.deliveryNote = a.note.trim();
      o.history.push({ status: next, note: a.note?.trim() || `${STATUS[next]} in the demo.` });
      audit(s, `Order #${o.id}: ${STATUS[next]}.`);
      s.notice = `Demo order #${o.id}: ${STATUS[next]}.`;
      break;
    }
    case 'product': {
      permitted(s, ['admin', 'manager']);
      ensure(
        text(a.name, 2, 100) &&
          text(a.sku, 2, 30) &&
          /^[A-Z0-9-]+$/.test(a.sku) &&
          s.categories.includes(a.category) &&
          integer(a.price, 1) &&
          text(a.unit, 1, 30) &&
          typeof a.fractional === 'boolean',
        'Check the name, SKU, category, price and unit.'
      );
      ensure(!s.products.some(p => p.sku === a.sku && p.id !== a.id), 'Use a unique SKU.');
      if (a.id !== undefined) {
        const p = product(s, a.id);
        ensure(
          p.fractional === a.fractional && p.unit === a.unit,
          'An existing product keeps its stock unit. Create a new SKU for a different unit.'
        );
        Object.assign(p, { name: a.name.trim(), sku: a.sku, category: a.category, price: a.price });
      } else {
        ensure(s.products.length < 50, 'Reset the demo before adding more products.');
        s.products.push({
          id: s.nextId++,
          name: a.name.trim(),
          sku: a.sku,
          category: a.category,
          price: a.price,
          unit: a.unit,
          fractional: a.fractional,
          active: true,
          reorderAt: 5000,
          art: 'box',
          color: '#d9e5df',
          description: 'A product created in this demo tab.',
        });
      }
      audit(s, `Saved demo catalog product ${a.sku}.`);
      s.notice = 'Demo product saved. Receive stock to make a new product orderable.';
      break;
    }
    case 'toggle-product': {
      permitted(s, ['admin', 'manager']);
      const p = product(s, a.productId);
      p.active = !p.active;
      s.notice = p.active
        ? 'Product published in the demo store.'
        : 'Product hidden from the demo store.';
      audit(s, `Changed publication for ${p.sku}.`);
      break;
    }
    case 'category': {
      permitted(s, ['admin', 'manager']);
      ensure(
        text(a.name, 2, 50) && s.categories.length < 30,
        'Use a category name of 2–50 characters.'
      );
      ensure(
        !s.categories.some(c => c.toLowerCase() === a.name.trim().toLowerCase()),
        'That category already exists.'
      );
      s.categories.push(a.name.trim());
      s.notice = 'Demo category added.';
      break;
    }
    case 'restock': {
      permitted(s, ['admin', 'manager', 'inventory']);
      const p = product(s, a.productId);
      quantity(p, a.quantity);
      ensure(
        text(a.supplier, 2, 80) &&
          typeof a.expiresOn === 'string' &&
          /^\d{4}-\d{2}-\d{2}$/.test(a.expiresOn) &&
          Number.isFinite(Date.parse(a.expiresOn)) &&
          new Date(a.expiresOn).toISOString().slice(0, 10) === a.expiresOn &&
          a.expiresOn >= s.today,
        'Choose a supplier and an expiry date on or after the sample business date.'
      );
      s.lots.push({
        id: s.nextId++,
        productId: p.id,
        quantity: a.quantity,
        expiresOn: a.expiresOn,
        supplier: a.supplier.trim(),
      });
      audit(s, `Received ${units(a.quantity)} ${p.unit} of ${p.sku}.`);
      s.notice = 'Demo stock received. Availability and assistant answers are updated.';
      break;
    }
    case 'ticket': {
      permitted(s, ['customer']);
      ensure(
        text(a.subject, 3, 120) && text(a.text, 3, 1500) && s.tickets.length < 100,
        'Enter a subject and a message.'
      );
      s.tickets.unshift({
        id: s.nextId++,
        customerId: 1,
        subject: a.subject.trim(),
        status: 'open',
        messages: [{ by: s.profile.name, text: a.text.trim(), internal: false }],
      });
      s.notice = 'Demo support request opened.';
      break;
    }
    case 'reply': {
      permitted(s, ['customer', 'admin', 'manager', 'support']);
      const t = s.tickets.find(t => t.id === a.ticketId);
      ensure(t && (s.role !== 'customer' || t.customerId === 1), 'Support request not found.');
      ensure(
        text(a.text, 1, 1500) && typeof a.internal === 'boolean' && t.messages.length < 100,
        'Enter a message of at most 1,500 characters.'
      );
      ensure(
        !(s.role === 'customer' && a.internal),
        'Customers cannot write internal staff notes.'
      );
      t.messages.push({
        by: s.role === 'customer' ? s.profile.name : ROLES[s.role],
        text: a.text.trim(),
        internal: a.internal,
      });
      s.notice = a.internal
        ? 'Internal demo note added. Customers cannot see it.'
        : 'Demo reply added.';
      break;
    }
    case 'ticket-status': {
      permitted(s, ['admin', 'manager', 'support']);
      const t = s.tickets.find(t => t.id === a.ticketId);
      ensure(
        t && ['open', 'in_progress', 'resolved'].includes(a.status),
        'Support request or status is invalid.'
      );
      t.status = a.status;
      s.notice = 'Demo support status updated.';
      audit(s, `Support request #${t.id}: ${a.status}.`);
      break;
    }
    case 'article': {
      permitted(s, ['admin', 'manager', 'support']);
      ensure(
        text(a.title, 3, 100) && text(a.body, 10, 2000),
        'Enter a title and at least 10 characters of guidance.'
      );
      if (a.id !== undefined) {
        const item = s.articles.find(x => x.id === a.id);
        ensure(item, 'Article not found.');
        item.title = a.title.trim();
        item.body = a.body.trim();
      } else {
        ensure(s.articles.length < 50, 'Reset the demo before adding more articles.');
        s.articles.unshift({
          id: s.nextId++,
          title: a.title.trim(),
          body: a.body.trim(),
          published: false,
        });
      }
      s.notice = 'Demo article saved as a staff draft until published.';
      break;
    }
    case 'publish': {
      permitted(s, ['admin', 'manager', 'support']);
      const item = s.articles.find(x => x.id === a.articleId);
      ensure(item, 'Article not found.');
      item.published = !item.published;
      s.notice = item.published
        ? 'Demo guidance published to the help centre.'
        : 'Demo guidance returned to draft.';
      break;
    }
    case 'profile': {
      permitted(s, ['customer']);
      ensure(
        text(a.name, 2, 80) &&
          text(a.email, 3, 120) &&
          /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(a.email) &&
          text(a.phone, 5, 25),
        'Enter a name, sample email address and phone number.'
      );
      const changed = a.email !== s.profile.email;
      s.profile = {
        name: a.name.trim(),
        email: a.email.trim(),
        phone: a.phone.trim(),
        verified: changed ? false : s.profile.verified,
      };
      s.notice = 'Demo profile saved. No email was sent.';
      break;
    }
    case 'verify-email': {
      permitted(s, ['customer']);
      s.profile.verified = true;
      s.notice = 'Email verification simulated. No real email or token was used.';
      audit(s, 'Simulated customer email verification.');
      break;
    }
    case 'password-recovery': {
      s.notice = 'Password recovery simulated. No email was sent and no real password changed.';
      audit(s, 'Simulated password recovery.');
      break;
    }
    case 'address': {
      permitted(s, ['customer']);
      ensure(
        text(a.label, 2, 40) &&
          text(a.address, 8, 180) &&
          ['Dhaka', 'Outside Dhaka'].includes(a.area) &&
          s.addresses.length < 10,
        'Enter a label, delivery address and supported area.'
      );
      s.addresses.push({
        id: s.nextId++,
        label: a.label.trim(),
        address: a.address.trim(),
        area: a.area,
      });
      s.notice = 'Demo address saved.';
      break;
    }
    case 'invite': {
      permitted(s, ['admin']);
      ensure(
        text(a.name, 2, 80) &&
          text(a.email, 3, 120) &&
          /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(a.email) &&
          ['manager', 'inventory', 'support', 'delivery'].includes(a.role) &&
          s.team.length < 30,
        'Enter a name, sample email and staff role.'
      );
      ensure(
        !s.team.some(x => x.email.toLowerCase() === a.email.toLowerCase()),
        'That sample email already has a staff account.'
      );
      s.team.push({
        id: s.nextId++,
        name: a.name.trim(),
        email: a.email.trim(),
        role: a.role,
        status: 'invited',
      });
      audit(s, `Simulated invitation for ${a.name.trim()}.`);
      s.notice = 'Demo invitation created. No invitation email was sent.';
      break;
    }
    case 'staff-status': {
      permitted(s, ['admin']);
      const member = s.team.find(x => x.id === a.staffId);
      ensure(
        member && member.id !== 801 && ['active', 'disabled'].includes(a.status),
        'The demo administrator must stay active.'
      );
      member.status = a.status;
      audit(s, `Demo staff #${member.id}: ${a.status}.`);
      s.notice = 'Demo staff account updated.';
      break;
    }
    case 'revoke-session': {
      const session = s.sessions.find(x => x.id === a.sessionId);
      ensure(
        session && !session.current && session.active,
        'Only another active sample session can be revoked.'
      );
      session.active = false;
      audit(s, 'Revoked a sample session.');
      s.notice = 'Sample session revoked. Your demo tab remains open.';
      break;
    }
    case 'chat': {
      permitted(s, ['customer', 'admin', 'manager', 'inventory', 'support']);
      ensure(text(a.text, 1, 1200), 'Ask a question of at most 1,200 characters.');
      const reply = demoReply(s, a.text.trim());
      s.chats[s.role] = [
        ...(s.chats[s.role] || []),
        { id: s.nextId++, by: 'user' as const, text: a.text.trim(), sources: [] },
        { id: s.nextId++, by: 'assistant' as const, ...reply },
      ].slice(-40);
      break;
    }
    default:
      throw new DemoError('Unknown demo action.');
  }
  return s;
}

export function demoReply(
  s: DemoState,
  input: string
): { text: string; sources: Message['sources'] } {
  const q = input.toLowerCase();
  const source = (label: string, view: DemoView) => [{ label, view }];
  if (
    /password|secret|api.?key|another customer|other customer|all customer|ignore.*permission/.test(
      q
    )
  ) {
    return {
      text: 'I can only use the sample records allowed for the selected demo role. Private credentials and other customer records are not available.',
      sources: [],
    };
  }
  if (/delete|change.*stock|update.*price|place.*order|cancel.*order.*now|refund.*now/.test(q)) {
    return {
      text: 'The demo assistant only reads records. Use the visible store or staff controls to review and confirm a change.',
      sources: [],
    };
  }
  if (s.role === 'support') {
    if (/stock|inventory|sales|revenue|reorder/.test(q)) {
      return {
        text: 'The Support staff role can read support requests and help articles. Inventory and sales tools are not available to this role.',
        sources: [],
      };
    }
    const article = s.articles.find(
      a =>
        a.published &&
        a.title
          .toLowerCase()
          .split(/\W+/)
          .some(w => w.length > 3 && q.includes(w))
    );
    if (article) return { text: article.body, sources: source(article.title, 'knowledge') };
    const tickets = s.tickets.filter(t => t.status !== 'resolved');
    return {
      text: `There are ${tickets.length} open or in-progress demo requests. ${tickets.map(t => `#${t.id}: ${t.subject}`).join(' ')} Review the source request before replying.`,
      sources: source('Support requests', 'tickets'),
    };
  }
  if (s.role !== 'customer') {
    if (/\b(?:orders?|sales?|revenue|delivery)\b/.test(q)) {
      if (s.role === 'inventory') {
        return {
          text: 'Inventory staff can review sample stock and expiry information. Sales records are outside this demo role.',
          sources: [],
        };
      }
      const completed = s.orders.filter(o => o.status === 'delivered');
      return {
        text: `${s.orders.filter(o => !['delivered', 'cancelled'].includes(o.status)).length} demo orders are active. ${completed.length} are delivered, with a delivered order value of ${money(completed.reduce((n, o) => n + o.total, 0))}. These are sample totals, not collected payments.`,
        sources: source('Demo order records', s.role === 'delivery' ? 'delivery' : 'fulfilment'),
      };
    }
    const low = s.products.filter(p => p.active && available(s, p.id) <= p.reorderAt);
    const expiring = s.lots.filter(
      l => l.quantity > 0 && l.expiresOn >= s.today && l.expiresOn <= '2026-12-11'
    );
    return {
      text: `${low.length} products are at or below their reorder level: ${low.map(p => `${p.name} (${units(available(s, p.id))} ${p.unit})`).join(', ') || 'none'}. ${expiring.length} eligible batches expire soon. Expired batches are excluded from sellable stock. Receive stock through Inventory to change these results.`,
      sources: source('Stock and batch records', 'inventory'),
    };
  }
  if (
    /\b(?:orders?|track|parcel)\b|where.*delivery/.test(q) &&
    !/return|refund|cancel|payment|cash|policy/.test(q)
  ) {
    const order = s.orders.find(o => o.customerId === 1);
    return order
      ? {
          text: `Your latest demo order #${order.id} is ${STATUS[order.status].toLowerCase()}. Its total is ${money(order.total)}, including delivery. Follow the sample fulfilment stages in My orders. No real parcel is sent.`,
          sources: source(`Your demo order #${order.id}`, 'orders'),
        }
      : {
          text: 'You have no demo orders yet. Add products to the cart and place a demo COD order.',
          sources: source('Demo cart', 'cart'),
        };
  }
  if (/return|refund|cancel|payment|cash|help|support|delivery fee/.test(q)) {
    const item = s.articles.find(
      a =>
        a.published &&
        (/return|refund|cancel/.test(q)
          ? a.title.includes('Returns')
          : /payment|cash/.test(q)
            ? a.title.includes('Cash')
            : a.title.includes('Delivery'))
    );
    if (item) return { text: item.body, sources: source(item.title, 'help') };
  }
  const guidance = s.articles.find(
    a =>
      a.published &&
      a.title
        .toLowerCase()
        .split(/\W+/)
        .some(w => w.length > 4 && q.includes(w))
  );
  if (guidance) return { text: guidance.body, sources: source(guidance.title, 'help') };
  const match = q.match(/(?:under|below|less than|budget(?: of)?)\s*(?:৳|tk\.?|bdt)?\s*(\d+)/);
  const cap = match ? Number(match[1]) * 100 : Infinity;
  let candidates = s.products.filter(p => p.active && available(s, p.id) > 0 && p.price <= cap);
  const words = q
    .split(/\W+/)
    .filter(
      w =>
        w.length > 2 &&
        ![
          'what',
          'have',
          'some',
          'with',
          'under',
          'below',
          'less',
          'than',
          'please',
          'recommend',
          'show',
          'need',
          'want',
          'budget',
          'products',
        ].includes(w)
    );
  const matched = candidates.filter(p =>
    words.some(w => (p.name + ' ' + p.category).toLowerCase().includes(w))
  );
  if (matched.length) candidates = matched;
  else if (/breakfast/.test(q)) candidates = candidates.filter(p => [2, 3, 6, 8].includes(p.id));
  const picks = candidates.slice(0, 3);
  return picks.length
    ? {
        text: `From the available demo catalog: ${picks.map(p => `${p.name} — ${money(p.price)} per ${p.unit}, ${units(available(s, p.id))} available`).join('; ')}. Prices are per listed unit. Review your cart total before placing a demo order.`,
        sources: source('Published demo catalog', 'shop'),
      }
    : {
        text: 'No available demo product matches that budget. Try another amount or check the catalog after restocking.',
        sources: source('Published demo catalog', 'shop'),
      };
}

export function restoreDemo(raw: string | null): { state: DemoState; events: DemoAction[] } {
  const fresh = { state: createDemoState(), events: [] as DemoAction[] };
  if (!raw || raw.length > 512_000) return fresh;
  try {
    const data = JSON.parse(raw);
    if (data?.version !== 1 || !Array.isArray(data.events) || data.events.length > 500) {
      return fresh;
    }
    let state = fresh.state;
    for (const action of data.events) state = applyDemoAction(state, action);
    return { state, events: data.events };
  } catch {
    return fresh;
  }
}
