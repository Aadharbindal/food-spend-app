/**
 * Whether the phone has a connection. The one module that touches NetInfo; everything else asks
 * TanStack Query's `onlineManager`, directly or through `useOnline`.
 */
import { addEventListener, configure } from '@react-native-community/netinfo';
import { onlineManager } from '@tanstack/react-query';
import { useSyncExternalStore } from 'react';

/** Follows the phone's connection. Wired once, by the root layout; returns how to stop. */
export function watchConnection(): () => void {
  // Its own probe asks a third party's server whether the internet works. Never do that.
  configure({ reachabilityShouldRun: () => false });
  const stop = addEventListener(({ isConnected }) =>
    // Null until the phone has answered.
    onlineManager.setOnline(isConnected !== false),
  );
  return () => {
    stop();
    onlineManager.setOnline(true);
  };
}

const subscribe = (listener: () => void) => onlineManager.subscribe(listener);
const isOnline = () => onlineManager.isOnline();

export function useOnline(): boolean {
  return useSyncExternalStore(subscribe, isOnline);
}
