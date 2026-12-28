/**
 * Whether the app shows invented orders, for somebody who has none yet to look around. In memory
 * only: closing the app ends it, and so do signing out and going to add invoices.
 */
import { useSyncExternalStore } from 'react';

let on = false;
const listeners = new Set<() => void>();

function set(next: boolean): void {
  if (next === on) return;
  on = next;
  listeners.forEach((listener) => listener());
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};

export const sampleMode = { start: () => set(true), end: () => set(false) };

export const useSampleMode = (): boolean => useSyncExternalStore(subscribe, () => on);
