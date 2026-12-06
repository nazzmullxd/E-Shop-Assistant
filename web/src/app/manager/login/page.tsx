import {Suspense} from 'react';
import {ManagerLoginForm} from '@/components/manager/manager-login-form';
import {AuthLoading} from '@/components/shared/auth-loading';
export default function ManagerLogin(){return <Suspense fallback={<AuthLoading audience="staff" stage="login"/>}><ManagerLoginForm/></Suspense>;}
