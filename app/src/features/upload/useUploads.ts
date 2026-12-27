import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useSyncExternalStore } from 'react';

import { useAuthGate } from '@/features/auth/AuthGate';
import { ORDERS_QUERY_KEY } from '@/features/orders/queries';
import { onForeground } from '@/lib/foreground';
import { wakeServer } from '@/lib/serverWake';
import { forUpload } from '@/lib/shareNews';
import { isResting, readQueue, start, subscribeQueue } from '@/lib/uploadQueue';

import { useOpenUpload } from './useOpenUpload';
import { useUntoldNews } from './useShareNews';

/** Home reads its orders again after this many uploads, and once more at the end. */
const REREAD_EVERY = 10;

/** Keeps uploads going while the app's own screens are open. For the main layout. */
export function useUploads(): void {
  const ready = useAuthGate().phase === 'ready';
  useEffect(() => {
    if (!ready) return;
    const goOn = () => {
      wakeServer();
      start();
    };
    goOn();
    return onForeground(goOn);
  }, [ready]);
  useOpenOnShare(ready);
  useRereadOrders();
}

/**
 * A share opens the upload screen, once the user is signed in. Not one that brought only files
 * shared before, or that cannot be opened any more: that is mostly Android handing over an old
 * share when the user returns to the app. Home says so in a line that leads to the upload screen.
 */
function useOpenOnShare(ready: boolean): void {
  const toShow = forUpload(useUntoldNews());
  const openUpload = useOpenUpload();
  /** What the screen was opened for already: an old share must not open it again. */
  const opened = useRef(0);
  useEffect(() => {
    if (!ready) return;
    if (toShow > opened.current) openUpload();
    opened.current = toShow;
  }, [ready, toShow, openUpload]);
}

const readAnswers = () => readQueue().answers;
const readResting = () => isResting(readQueue());

/**
 * A hundred files must not make Home read everything a hundred times. Only these two values are
 * followed, or the whole layout would render on every step of every file.
 */
function useRereadOrders(): void {
  const queryClient = useQueryClient();
  const answers = useSyncExternalStore(subscribeQueue, readAnswers);
  const resting = useSyncExternalStore(subscribeQueue, readResting);
  const read = useRef(answers);
  useEffect(() => {
    const unread = answers - read.current;
    if (unread < (resting ? 1 : REREAD_EVERY)) return;
    read.current = answers;
    void queryClient.invalidateQueries({ queryKey: ORDERS_QUERY_KEY });
  }, [answers, resting, queryClient]);
}
