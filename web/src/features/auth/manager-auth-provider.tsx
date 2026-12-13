'use client';
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import {
  createManagerSession,
  type ManagerSession,
  type ManagerSnapshot,
} from './manager-session.ts';
type Context = ManagerSnapshot & { session: ManagerSession };
const ManagerContext = createContext<Context | null>(null);
export function ManagerAuthProvider({ children }: { children: ReactNode }) {
  const [session] = useState(() => createManagerSession());
  const [view, setView] = useState<ManagerSnapshot>(() => session.snapshot());
  useEffect(() => {
    const unsub = session.subscribe(() => setView(session.snapshot()));
    void session.bootstrap().catch(() => {});
    return unsub;
  }, [session]);
  return <ManagerContext.Provider value={{ ...view, session }}>{children}</ManagerContext.Provider>;
}
export function useManagerAuth() {
  const value = useContext(ManagerContext);
  if (!value) throw new Error('ManagerAuthProvider required.');
  return value;
}
