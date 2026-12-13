import { InventoryPanel } from '@/features/inventory/inventory-panel';
export const dynamic = 'force-dynamic';
export default async function InventoryPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const raw = await searchParams;
  const value =
    typeof raw.variant_id === 'string' &&
    /^[1-9]\d*$/.test(raw.variant_id) &&
    Number.isSafeInteger(Number(raw.variant_id))
      ? raw.variant_id
      : '';
  return <InventoryPanel initialVariantId={value} />;
}
