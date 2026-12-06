import {CustomerGuard} from '@/components/customer/customer-guard';
import {AddressesPanel} from '@/components/customer/addresses-panel';
export default function Page(){return <CustomerGuard><AddressesPanel/></CustomerGuard>;}
