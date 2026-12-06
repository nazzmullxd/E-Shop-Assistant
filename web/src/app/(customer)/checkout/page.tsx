import {CustomerGuard} from '@/components/customer/customer-guard';
import {CheckoutPanel} from '@/components/customer/checkout-panel';
export default function Page(){return <CustomerGuard><CheckoutPanel/></CustomerGuard>;}
