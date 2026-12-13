import type { SVGProps, ReactNode } from 'react';

export type ManagerIconName =
  | 'grid'
  | 'layers'
  | 'box'
  | 'warehouse'
  | 'clipboard'
  | 'truck'
  | 'menu'
  | 'panel'
  | 'chevron'
  | 'logout'
  | 'refresh'
  | 'arrow'
  | 'alert'
  | 'clock'
  | 'check'
  | 'lock'
  | 'search'
  | 'user'
  | 'close'
  | 'plus'
  | 'external'
  | 'agent'
  | 'support'
  | 'book';

/** Local, dependency-free stroke icons shared by the manager workspace. */
export function ManagerIcon({
  name,
  size = 20,
  ...props
}: { name: ManagerIconName; size?: number } & Omit<SVGProps<SVGSVGElement>, 'name'>) {
  const paths: Record<ManagerIconName, ReactNode> = {
    agent: (
      <>
        <rect x="4" y="6" width="16" height="14" rx="3" />
        <path d="M12 2v4M8 11h.01M16 11h.01M8 16h8M1 11v4M23 11v4" />
      </>
    ),
    support: (
      <>
        <path d="M4 13V10a8 8 0 0 1 16 0v7a4 4 0 0 1-4 4h-4" />
        <rect x="2" y="10" width="4" height="7" rx="2" />
        <rect x="18" y="10" width="4" height="7" rx="2" />
      </>
    ),
    book: (
      <>
        <path d="M12 5C8 2 4 3 2 4v15c4-2 7-1 10 1 3-2 6-3 10-1V4c-3-1-6-2-10 1ZM12 5v15" />
      </>
    ),
    grid: (
      <>
        <rect x="3" y="3" width="7" height="7" rx="1.5" />
        <rect x="14" y="3" width="7" height="7" rx="1.5" />
        <rect x="3" y="14" width="7" height="7" rx="1.5" />
        <rect x="14" y="14" width="7" height="7" rx="1.5" />
      </>
    ),
    layers: (
      <>
        <path d="m12 2 9 5-9 5-9-5 9-5Z" />
        <path d="m3 12 9 5 9-5M3 17l9 5 9-5" />
      </>
    ),
    box: (
      <>
        <path d="m3 7 9 5 9-5-9-5-9 5ZM3 7v10l9 5 9-5V7M12 12v10" />
      </>
    ),
    warehouse: (
      <>
        <path d="M3 21V8l9-5 9 5v13M3 10h18M7 21v-8h10v8M7 17h10" />
      </>
    ),
    clipboard: (
      <>
        <rect x="5" y="4" width="14" height="18" rx="2" />
        <path d="M9 4.5h6M9 10h6m-6 4h6m-6 4h4" />
      </>
    ),
    truck: (
      <>
        <path d="M2 6h12v11H2zM14 10h4l4 4v3h-8M6 20a2 2 0 1 0 0-4 2 2 0 0 0 0 4Zm12 0a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z" />
      </>
    ),
    menu: <path d="M4 7h16M4 12h16M4 17h16" />,
    panel: (
      <>
        <rect x="3" y="3" width="18" height="18" rx="2" />
        <path d="M9 3v18" />
      </>
    ),
    chevron: <path d="m9 18 6-6-6-6" />,
    logout: (
      <>
        <path d="M10 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h5m5-4 4-4-4-4m4 4H9" />
      </>
    ),
    refresh: (
      <>
        <path d="M20 11a8 8 0 0 0-14-5L4 8M4 3v5h5M4 13a8 8 0 0 0 14 5l2-2m0 5v-5h-5" />
      </>
    ),
    arrow: <path d="M4 12h16m-6-6 6 6-6 6" />,
    alert: (
      <>
        <path d="m12 3 10 18H2L12 3ZM12 9v5m0 3v.5" />
      </>
    ),
    clock: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M12 7v5l3 2" />
      </>
    ),
    check: <path d="m4 12 5 5L20 6" />,
    lock: (
      <>
        <rect x="5" y="10" width="14" height="11" rx="2" />
        <path d="M8 10V7a4 4 0 0 1 8 0v3" />
      </>
    ),
    search: (
      <>
        <circle cx="11" cy="11" r="7" />
        <path d="m16 16 5 5" />
      </>
    ),
    user: (
      <>
        <circle cx="12" cy="8" r="4" />
        <path d="M4 21a8 8 0 0 1 16 0" />
      </>
    ),
    close: <path d="M5 5 19 19M19 5 5 19" />,
    plus: <path d="M12 4v16M4 12h16" />,
    external: (
      <>
        <path d="M13 4h7v7m0-7-9 9" />
        <path d="M20 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h5" />
      </>
    ),
  };
  return (
    <svg
      {...props}
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
      focusable="false"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {paths[name]}
    </svg>
  );
}
