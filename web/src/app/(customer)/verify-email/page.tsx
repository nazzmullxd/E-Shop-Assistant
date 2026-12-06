import {Suspense} from 'react';
import {VerificationForm} from '@/components/customer/verification-form';
import {AuthLoading} from '@/components/shared/auth-loading';
export default function Page(){return <Suspense fallback={<AuthLoading audience="customer" stage="verify"/>}><VerificationForm/></Suspense>;}
