import type { Metadata } from 'next';
import { DemoApp } from '@/features/demo/demo-app';
import { VIEWS, type DemoView } from '@/features/demo/model';
import '@/features/demo/demo.css';

export const metadata: Metadata = {
  title: 'SmartStock Demo | Explore the connected store',
  description:
    'Try shopping, inventory, order fulfilment, delivery, support and simulated assistants with isolated sample data.',
  robots: { index: false, follow: false },
};
export default async function DemoPage({
  searchParams,
}: {
  searchParams: Promise<{ view?: string | string[] }>;
}) {
  const query = await searchParams;
  const view =
    typeof query.view === 'string' && Object.hasOwn(VIEWS, query.view)
      ? (query.view as DemoView)
      : 'shop';
  return <DemoApp view={view} />;
}
