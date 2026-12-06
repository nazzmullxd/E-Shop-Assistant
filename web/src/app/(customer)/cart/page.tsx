import {CustomerGuard} from '@/components/customer/customer-guard';
import {CartPanel} from '@/components/customer/cart-panel';
export default function Page(){return <CustomerGuard><CartPanel/></CustomerGuard>;}
