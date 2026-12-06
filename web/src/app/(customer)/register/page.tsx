import {Suspense} from 'react';
import {RegisterForm} from '@/components/customer/register-form';
import {AuthLoading} from '@/components/shared/auth-loading';
export default function Page(){return <Suspense fallback={<AuthLoading audience="customer" stage="register"/>}><RegisterForm/></Suspense>;}
