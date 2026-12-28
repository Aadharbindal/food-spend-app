import type { UseQueryResult } from '@tanstack/react-query';
import { router } from 'expo-router';
import { CloudOff } from 'lucide-react-native';
import { useEffect, useState } from 'react';

import { useOnline } from '@/lib/connection';
import { toApiError } from '@/lib/errors';
import { formatDate } from '@/lib/format';
import { useSampleMode } from '@/lib/sampleMode';
import { Banner } from '@/ui/primitives/Banner';

/** A read this long is worth a word; most are over before, also on every return to the app. */
const SLOW_READ_MS = 2_000;

/** What there is to say about the orders shown: that they are samples, or how old they are. */
export function StaleBanner({ query }: { query: UseQueryResult }) {
  return useSampleMode() ? (
    <Banner
      message="Sample orders, not yours."
      action={{ label: 'Add mine', onPress: () => router.navigate('/upload') }}
    />
  ) : (
    <Stale query={query} />
  );
}

/** Over saved data that cannot be read again now, could not be, or not yet: why, and its date. */
function Stale({ query }: { query: UseQueryResult }) {
  const online = useOnline();
  const slow = useSlow(query.isFetching);
  // `error` is there only after the last try, `failureReason` from the first failed one.
  const fresh = online && query.error === null && !slow;
  if (query.dataUpdatedAt === 0 || fresh) return null;
  const why = online ? whyStale(query.error ?? query.failureReason) : 'Offline.';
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
