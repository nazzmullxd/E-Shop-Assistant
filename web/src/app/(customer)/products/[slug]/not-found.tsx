import { ErrorState } from '@/components/states';
export default function ProductNotFound() {
  return (
    <ErrorState
      title="Product not found"
      message="This product may have been unpublished or is no longer available."
      href="/products"
      linkText="Browse products"
    />
  );
}
