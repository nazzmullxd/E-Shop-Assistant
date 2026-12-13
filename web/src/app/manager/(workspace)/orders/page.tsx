import { ManagerOrdersPanel } from '@/features/orders/manager-orders-panel';
export const dynamic = 'force-dynamic';
export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const raw = await searchParams;
  const page =
    typeof raw.page === 'string' && /^[1-9]\d{0,6}$/.test(raw.page) ? Number(raw.page) : 1;
  const status =
    typeof raw.status === 'string' &&
    [
      'pending',
      'confirmed',
      'processing',
      'packed',
      'out_for_delivery',
      'delivered',
      'cancelled',
      'failed_delivery',
    ].includes(raw.status)
      ? raw.status
      : '';
  return <ManagerOrdersPanel initialPage={page} initialStatus={status} />;
}
