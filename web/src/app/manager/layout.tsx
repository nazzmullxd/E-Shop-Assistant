import {ManagerAuthProvider} from '@/lib/manager/manager-auth-provider';
import type {ReactNode} from 'react';
export default function ManagerLayout({children}:{children:ReactNode}){return <ManagerAuthProvider>{children}</ManagerAuthProvider>;}
