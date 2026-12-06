import {CustomerGuard} from '@/components/customer/customer-guard';
import {AccountProfile} from '@/components/customer/account-profile';
export default function Page() {return <CustomerGuard><AccountProfile/></CustomerGuard>;}
