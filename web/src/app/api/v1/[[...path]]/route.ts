// Configured backend rewrites run before this route. An unconfigured preview fails closed.
export {
  serviceUnavailable as GET,
  serviceUnavailable as POST,
  serviceUnavailable as PUT,
  serviceUnavailable as PATCH,
  serviceUnavailable as DELETE,
  serviceUnavailable as OPTIONS,
  serviceUnavailable as HEAD,
} from '../../../../lib/service-unavailable.ts';
