import { OrderSkeleton } from '@/features/orders/order-components';
export default function Loading() {
  return (
    <div className="ss-account-page ss-customer-workspace">
      <header className="ss-account-heading">
        <div>
          <h1>My orders</h1>
          <p>Review your purchases and delivery updates.</p>
        </div>
      </header>
      <OrderSkeleton />
    </div>
  );
}
