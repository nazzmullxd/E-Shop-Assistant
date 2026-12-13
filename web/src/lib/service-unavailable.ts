/** Safe fallback when a deployment has no backend; never accepts business writes. */
export function serviceUnavailable(): Response {
  return Response.json(
    {
      error: {
        code: 'SERVICE_UNAVAILABLE',
        message: 'The service is unavailable. Please try again later.',
      },
    },
    {
      status: 503,
      headers: {
        'Cache-Control': 'private, no-store',
        'Retry-After': '300',
        'X-Content-Type-Options': 'nosniff',
      },
    }
  );
}
