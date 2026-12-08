/** Copy maintained bookmark assets into Next's public directory for every host. */
import { copyFile, mkdir } from 'node:fs/promises';

const root = new URL('../', import.meta.url);
await mkdir(new URL('public/_compat/', root), {recursive: true});
await copyFile(new URL('compatibility/legacy-link-bridge.html', root), new URL('public/_compat/bridge.html', root));
await copyFile(new URL('compatibility/legacy-route-bridge.mjs', root), new URL('public/legacy-route-bridge.mjs', root));
