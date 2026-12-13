import { ErrorState } from '@/components/states';
export default function NotFound() {
  return (
    <main id="main-content">
      <ErrorState
        title="Page not found"
        message="This route does not exist in the Next.js storefront."
      />
    </main>
  );
}
