/** Keep old email bookmarks same-origin and prevent token referrers on the redirect. */
export function GET(request: Request): Response {
  return new Response(null, {
    status: 302,
    headers: {
      Location: `/verify-email${new URL(request.url).search}`,
      'Referrer-Policy': 'no-referrer',
      'Cache-Control': 'private, no-store',
      'X-Content-Type-Options': 'nosniff',
      'X-Frame-Options': 'DENY',
    },
  });
}
