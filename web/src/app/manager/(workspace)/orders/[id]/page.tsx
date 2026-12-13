import { notFound } from 'next/navigation';
import { ManagerOrderDetailPanel } from '@/features/orders/manager-order-detail';
export const dynamic = 'force-dynamic';
export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^[1-9]\d*$/.test(id) || !Number.isSafeInteger(Number(id))) notFound();
  return <ManagerOrderDetailPanel orderId={Number(id)} />;
}
