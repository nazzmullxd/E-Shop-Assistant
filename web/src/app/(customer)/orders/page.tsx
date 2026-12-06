import {CustomerGuard} from '@/components/customer/customer-guard';
import {OrdersPanel} from '@/components/customer/orders-panel';
export default function Page(){return <CustomerGuard><OrdersPanel/></CustomerGuard>;}
