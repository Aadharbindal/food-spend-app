import { useQueryClient } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useEffect, useRef, useSyncExternalStore } from 'react';

import { useAuthGate } from '@/features/auth/AuthGate';
import { ORDERS_QUERY_KEY } from '@/features/orders/queries';
import { onForeground } from '@/lib/foreground';
import { readShareNews, subscribeShareNews } from '@/lib/shareIntake';
import { isResting, readQueue, start, subscribeQueue } from '@/lib/uploadQueue';

/** Home reads its orders again after this many uploads, and once more at the end. */
const REREAD_EVERY = 10;

/** Keeps uploads going while the app's own screens are open. For the main layout. */
export function useUploads(): void {
  const ready = useAuthGate().phase === 'ready';
  useEffect(() => {
    if (!ready) return;
    start();
    return onForeground(start);
  }, [ready]);
  useOpenOnShare(ready);
  useRereadOrders();
}

/**
 * A share opens the upload screen, once the user is signed in. Not one that brought only what was
 * shared before: that is Android handing over an old share when the user returns to the app. The
 * upload screen tells of it when it is opened.
 */
function useOpenOnShare(ready: boolean): void {
  const news = useSyncExternalStore(subscribeShareNews, readShareNews);
  useEffect(() => {
    if (!ready || news === null) return;
    const onlyOld = news.added === 0 && news.skipped > 0;
    if (!onlyOld) router.navigate('/upload');
  }, [ready, news]);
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
