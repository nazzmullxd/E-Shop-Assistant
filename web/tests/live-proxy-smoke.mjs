/** Opt-in integration check; run only after npm install + Next.js and FastAPI are running. */
import process from 'node:process';

const base = process.env.NEXTJS_BASE_URL || 'http://127.0.0.1:3000';
const response = await fetch(new URL('/api/v1/health/live', base), {
  signal: AbortSignal.timeout(5000),
  cache: 'no-store',
});
if (!response.ok) throw new Error(`Proxy response ${response.status}`);
const body = await response.json();
if (body.status !== 'ok') throw new Error('Unexpected API liveness response');
console.log('Next.js rewrite -> FastAPI liveness: OK');
