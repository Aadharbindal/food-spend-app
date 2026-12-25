/** What the app does when the user comes back to it: Android keeps it in memory for days. */
import { focusManager } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { AppState } from 'react-native';

/** Runs `listener` on every return to the foreground. Returns how to stop. */
export function onForeground(listener: () => void): () => void {
  const subscription = AppState.addEventListener('change', (state) => {
    if (state === 'active') listener();
  });
  return () => subscription.remove();
}

/**
 * Has TanStack Query read what is on screen again on every return: on a phone it cannot see that
 * by itself. Wired once, by the root layout. Returns how to stop.
 */
export function refetchOnForeground(): () => void {
  const subscription = AppState.addEventListener('change', (state) =>
    focusManager.setFocused(state === 'active'),
  );
  return () => {
    subscription.remove();
    focusManager.setFocused(undefined);
  };
}

/** The time (epoch ms) the screen opened, or the user last came back to the app. */
export function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => onForeground(() => setNow(Date.now())), []);
  return now;
}
