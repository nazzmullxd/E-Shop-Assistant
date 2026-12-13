'use client';

import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import {
  createCustomerSession,
  type CustomerSnapshot,
  type CustomerSession,
} from './customer-session.ts';

type CustomerAuth = CustomerSnapshot & { session: CustomerSession };
const AuthContext = createContext<CustomerAuth | null>(null);
export function CustomerAuthProvider({ children }: { children: ReactNode }) {
  const [session] = useState(() => createCustomerSession());
  const [view, setView] = useState<CustomerSnapshot>(() => session.snapshot());
  useEffect(() => {
    const unsubscribe = session.subscribe(() => setView(session.snapshot()));
    void session.bootstrap().catch(() => {}); // 'unavailable' is presented to the customer.
    return unsubscribe;
  }, [session]);
  return <AuthContext.Provider value={{ ...view, session }}>{children}</AuthContext.Provider>;
}
export function useCustomerAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error('Customer session must be used inside CustomerAuthProvider.');
  return value;
}
