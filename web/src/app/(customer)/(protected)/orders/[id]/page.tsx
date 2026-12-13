import { OrderDetailPanel } from '@/features/orders/order-detail-panel';
import Link from 'next/link';
import { CustomerAccountLayout } from '@/features/account/customer-account-layout';
export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const valid = /^[1-9]\d*$/.test(id) && Number.isSafeInteger(Number(id));
  return valid ? (
    <OrderDetailPanel key={id} orderId={Number(id)} />
  ) : (
    <CustomerAccountLayout
      active="orders"
      title="Order details"
      description="Review your order and delivery updates."
    >
      <section className="ss-order-card ss-order-empty">
        <h2>Order not available</h2>
        <p>This order is unavailable for your account or no longer exists.</p>
        <Link className="ss-account-primary" href="/orders">
          My orders
        </Link>
      </section>
    </CustomerAccountLayout>
  );
}
