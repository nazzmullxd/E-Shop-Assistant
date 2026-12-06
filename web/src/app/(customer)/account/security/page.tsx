import {CustomerGuard} from '@/components/customer/customer-guard';
import {AccountSecurity} from '@/components/customer/account-security';
export default function Page() {return <CustomerGuard><AccountSecurity/></CustomerGuard>;}
