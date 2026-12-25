import type { UseQueryResult } from '@tanstack/react-query';
import { CloudOff } from 'lucide-react-native';
import { useEffect, useState } from 'react';

import { toApiError } from '@/lib/errors';
import { formatDate } from '@/lib/format';
import { Banner } from '@/ui/primitives/Banner';

/** A read this long is worth a word; most are over before, also on every return to the app. */
const SLOW_READ_MS = 2_000;

/** Over saved data that could not be read again, or not yet: why, and from when it is. */
export function StaleBanner({ query }: { query: UseQueryResult }) {
  const slow = useSlow(query.isFetching);
  // `error` is there only after the last try, `failureReason` from the first failed one.
  if (query.dataUpdatedAt === 0 || (query.error === null && !slow)) return null;
  const why = whyStale(query.error ?? query.failureReason);
  const saved = formatDate(new Date(query.dataUpdatedAt).toISOString(), 'minute');
  return <Banner icon={CloudOff} message={`${why} Showing what was saved ${saved}.`} />;
}

function whyStale(cause: Error | null): string {
  if (cause === null) return 'Still refreshing.';
  return toApiError(cause).code === 'network' ? 'Offline.' : 'Couldn’t refresh.';
}

/** Whether `reading` has been true for a while without a break. */
function useSlow(reading: boolean): boolean {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    if (!reading) return undefined;
    const timer = setTimeout(() => setSlow(true), SLOW_READ_MS);
    return () => {
      clearTimeout(timer);
      setSlow(false);
    };
  }, [reading]);
  return reading && slow;
}
