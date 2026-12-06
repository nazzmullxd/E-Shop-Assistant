import {Suspense} from 'react';
import {LoginForm} from '@/components/customer/login-form';
import {AuthLoading} from '@/components/shared/auth-loading';
export default function Page(){return <Suspense fallback={<AuthLoading audience="customer" stage="login"/>}><LoginForm/></Suspense>;}
