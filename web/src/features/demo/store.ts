'use client';
import { useSyncExternalStore } from 'react';
import {
  applyDemoAction,
  createDemoState,
  restoreDemo,
  type DemoAction,
  type DemoState,
} from './model.ts';

const KEY = 'smartstock.demo.v1';
type Snapshot = { data: DemoState; error: string; storageAvailable: boolean };
const SERVER: Snapshot = { data: createDemoState(), error: '', storageAvailable: true };
let current: Snapshot | undefined;
let events: DemoAction[] = [];
const listeners = new Set<() => void>();
function getSnapshot(): Snapshot {
  if (typeof window === 'undefined') return SERVER;
  if (!current) {
    try {
      const saved = restoreDemo(window.sessionStorage.getItem(KEY));
      events = saved.events;
      current = { data: saved.state, error: '', storageAvailable: true };
    } catch {
      current = { ...SERVER, storageAvailable: false };
    }
  }
  return current;
}
function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
function notify() {
  for (const listener of listeners) listener();
}
function persist(data: DemoState) {
  let storageAvailable = true;
  try {
    window.sessionStorage.setItem(KEY, JSON.stringify({ version: 1, events }));
  } catch {
    storageAvailable = false;
  }
  current = { data, error: '', storageAvailable };
  notify();
}
export function demoAction(action: DemoAction): boolean {
  if (typeof window === 'undefined') return false;
  const snapshot = getSnapshot();
  try {
    if (events.length >= 500) {
      throw new Error('This demo session is full. Reset the demo to continue.');
    }
    const data = applyDemoAction(snapshot.data, action);
    events.push(structuredClone(action));
    persist(data);
    return true;
  } catch (error) {
    current = {
      ...snapshot,
      error: error instanceof Error ? error.message : 'The demo action could not be completed.',
    };
    notify();
    return false;
  }
}
export function resetDemo() {
  if (typeof window === 'undefined') return;
  events = [];
  persist(createDemoState());
}
export function useDemo() {
  return useSyncExternalStore(subscribe, getSnapshot, () => SERVER);
}
