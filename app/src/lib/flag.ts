/** One yes or no for the whole app, in memory; screens that read it follow it. */
import { useSyncExternalStore } from 'react';

export type Flag = {
  read: () => boolean;
  set: (next: boolean) => void;
  use: () => boolean;
};

export function createFlag(): Flag {
  let on = false;
  const listeners = new Set<() => void>();
  const read = () => on;
  const subscribe = (listener: () => void) => {
    listeners.add(listener);
    return () => void listeners.delete(listener);
  };
  return {
    read,
    set: (next) => {
      if (next === on) return;
      on = next;
      listeners.forEach((listener) => listener());
    },
    use: () => useSyncExternalStore(subscribe, read),
  };
}
