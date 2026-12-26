/** What the app does when the user comes back to it: Android keeps it in memory for days. */
import { focusManager } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { AppState } from 'react-native';

import { nextIndiaMidnight } from './format';

/** Runs `listener` on every return to the foreground. Returns how to stop. */
export function onForeground(listener: () => void): () => void {
  const subscription = AppState.addEventListener('change', (state) => {
    if (state === 'active') listener();
  });
  return () => subscription.remove();
}

/** Resolves when the app is on screen: at once if it is now. */
export function untilForeground(): Promise<void> {
  if (AppState.currentState === 'active') return Promise.resolve();
  return new Promise((resolve) => {
    const stop = onForeground(() => {
      stop();
      resolve();
    });
  });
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

/**
 * The time (epoch ms), good enough to tell the day: as of when the screen opened, the user last
 * came back to the app, or the day in India last changed. No timer runs in the background.
 */
export function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    let midnight: ReturnType<typeof setTimeout> | undefined;
    const awaitMidnight = () => {
      const at = Date.now();
      midnight = setTimeout(update, nextIndiaMidnight(at) - at);
    };
    const update = () => {
      clearTimeout(midnight);
      setNow(Date.now());
      awaitMidnight();
    };
    if (AppState.currentState !== 'background') awaitMidnight();
    const subscription = AppState.addEventListener('change', (state) => {
      if (state === 'active') update();
      else clearTimeout(midnight);
    });
    return () => {
      clearTimeout(midnight);
      subscription.remove();
    };
  }, []);
  return now;
}
