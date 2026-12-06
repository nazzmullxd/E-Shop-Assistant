import {CustomerGuard} from '@/components/customer/customer-guard';
import {CustomerSupport} from '@/components/customer/customer-support';

export default function Page() {
  return <CustomerGuard><CustomerSupport/></CustomerGuard>;
}
