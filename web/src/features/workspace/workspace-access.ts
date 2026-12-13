export type ManagerRole = 'support' | 'inventory' | 'manager' | 'super_admin';
export type ManagerIdentity = {
  id: number;
  full_name: string;
  email?: string | null;
  role: ManagerRole;
};
export type ManagerLink = {
  readonly label: string;
  readonly href: string;
  readonly permission: string | null;
  readonly section: string;
  readonly icon: string;
  readonly parent: string | null;
  readonly title?: string;
};
export const MANAGER_ROLES: readonly ManagerRole[] = Object.freeze([
  'support',
  'inventory',
  'manager',
  'super_admin',
]);
export const PERMISSIONS = {
  catalog: 'catalog.products.read',
  inventory: 'inventory.read',
  orders: 'orders.read',
  delivery: 'delivery.manage',
} as const;
/** Navigation, route permissions, section grouping and page titles have one definition. */
export const MANAGER_LINKS: readonly ManagerLink[] = [
  {
    label: 'Dashboard',
    title: 'Overview',
    href: '/manager',
    permission: null,
    section: 'Workspace',
    icon: 'grid',
    parent: null,
  },
  {
    label: 'Categories',
    href: '/manager/categories',
    permission: PERMISSIONS.catalog,
    section: 'Catalog',
    icon: 'layers',
    parent: 'Catalog',
  },
  {
    label: 'Products',
    href: '/manager/products',
    permission: PERMISSIONS.catalog,
    section: 'Catalog',
    icon: 'box',
    parent: 'Catalog',
  },
  {
    label: 'Inventory',
    href: '/manager/inventory',
    permission: PERMISSIONS.inventory,
    section: 'Operations',
    icon: 'warehouse',
    parent: 'Operations',
  },
  {
    label: 'Orders',
    href: '/manager/orders',
    permission: PERMISSIONS.orders,
    section: 'Operations',
    icon: 'clipboard',
    parent: 'Operations',
  },
  {
    label: 'Delivery',
    href: '/manager/delivery',
    permission: PERMISSIONS.delivery,
    section: 'Operations',
    icon: 'truck',
    parent: 'Operations',
  },
  {
    label: 'AI agent',
    href: '/manager/assistant',
    permission: 'assistant.manager.use',
    section: 'Assistance',
    icon: 'agent',
    parent: 'Assistance',
  },
  {
    label: 'Customer support',
    href: '/manager/support',
    permission: 'support.tickets.read',
    section: 'Assistance',
    icon: 'support',
    parent: 'Assistance',
  },
  {
    label: 'Published help',
    href: '/manager/knowledge',
    permission: 'knowledge_base.manage',
    section: 'Assistance',
    icon: 'book',
    parent: 'Assistance',
  },
  {
    label: 'Support agent',
    href: '/manager/support-assistant',
    permission: 'assistant.support.use',
    section: 'Assistance',
    icon: 'agent',
    parent: 'Assistance',
  },
  {
    label: 'Account security',
    href: '/manager/security',
    permission: null,
    section: 'Administration',
    icon: 'lock',
    parent: null,
  },
  {
    label: 'Staff accounts',
    href: '/manager/team',
    permission: 'team.manage',
    section: 'Administration',
    icon: 'user',
    parent: null,
  },
  {
    label: 'Authentication events',
    href: '/manager/auth-events',
    permission: 'auth_audit.read',
    section: 'Administration',
    icon: 'clock',
    parent: null,
  },
];
export const MANAGER_SECTIONS = [...new Set(MANAGER_LINKS.map(link => link.section))].map(
  title => ({
    title,
    items: MANAGER_LINKS.filter(link => link.section === title),
  })
);
export function isManagerRole(role: unknown): role is ManagerRole {
  return MANAGER_ROLES.includes(role as ManagerRole);
}
export function normalizePermissions(value: unknown): string[] | null {
  if (!Array.isArray(value) || value.some(p => typeof p !== 'string' || !p || p.length > 120)) {
    return null;
  }
  return [...new Set(value)];
}
export function canManage(
  user: unknown,
  permissions: string[] | null,
  permission: string | null = null
): boolean {
  return (
    isManagerRole((user as { role?: unknown } | null)?.role) &&
    Array.isArray(permissions) &&
    (permission === null || permissions.includes(permission))
  );
}
function managerRoute(path: string) {
  const base = /^\/manager\/(products|orders)\/[^/]+$/.exec(path);
  return MANAGER_LINKS.find(link => link.href === (base ? `/manager/${base[1]}` : path));
}
export function requiredManagerPermission(path: string): string | null | undefined {
  return managerRoute(path)?.permission;
}
export function managerPageInfo(path: string): {
  title: string;
  parent: string | null;
  href: string;
} {
  const link = managerRoute(path);
  if (!link) return { title: 'Workspace', parent: null, href: '/manager' };
  if (path !== link.href) {
    return {
      title: link.href.endsWith('/products') ? 'Product details' : 'Order details',
      parent: link.label,
      href: link.href,
    };
  }
  return {
    title: link.title ?? link.label,
    parent: link.parent,
    href: link.href,
  };
}
export function safeManagerReturnTo(value: unknown): string {
  if (
    typeof value !== 'string' ||
    !value.startsWith('/manager') ||
    value.startsWith('//') ||
    value.includes('\\') ||
    /[\x00-\x1f]/.test(value) ||
    /%2f|%5c|%0d|%0a/i.test(value)
  ) {
    return '/manager';
  }
  let url;
  try {
    url = new URL(value, 'https://local.invalid');
  } catch {
    return '/manager';
  }
  if (
    url.origin !== 'https://local.invalid' ||
    url.pathname === '/manager/login' ||
    requiredManagerPermission(url.pathname) === undefined
  ) {
    return '/manager';
  }
  return url.pathname;
}
export function managerLoginHref(path: string): string {
  const safe = safeManagerReturnTo(path);
  return safe === '/manager' ? '/manager/login' : '/manager/login?next=' + encodeURIComponent(safe);
}
export function activeManagerLink(path: string, href: string): boolean {
  return path === href || (href !== '/manager' && path.startsWith(href + '/'));
}
export function managerInitials(name: string | undefined | null): string {
  if (typeof name !== 'string') return 'ST';
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return parts.length
    ? parts
        .slice(0, 2)
        .map(part => part.charAt(0).toUpperCase())
        .join('')
    : 'ST';
}
export function staffRoleLabel(role: ManagerRole | undefined): string {
  return (
    {
      support: 'Support',
      inventory: 'Inventory',
      manager: 'Manager',
      super_admin: 'Super admin',
    } as const
  )[role ?? 'manager'];
}
