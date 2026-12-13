/** Imported only by server-rendered App Router pages, never by client bundles. */
import { resolveApiOrigin } from '../../../api-origin.ts';
import { createCatalogClient } from './catalog-client.ts';
export const catalog = createCatalogClient(fetch, resolveApiOrigin());
