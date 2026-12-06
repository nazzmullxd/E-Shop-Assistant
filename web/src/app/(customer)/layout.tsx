import type {ReactNode} from 'react';
import {CustomerChrome} from '@/components/customer/customer-chrome';
import {CustomerAuthProvider} from '@/lib/auth/auth-provider';
export default function CustomerLayout({children}:{children:ReactNode}) {
  return <CustomerAuthProvider><CustomerChrome>{children}</CustomerChrome></CustomerAuthProvider>;
}
