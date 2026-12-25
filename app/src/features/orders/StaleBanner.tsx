import type { UseQueryResult } from '@tanstack/react-query';
import { CloudOff } from 'lucide-react-native';

import { toApiError } from '@/lib/errors';
import { formatDate } from '@/lib/format';
import { Banner } from '@/ui/primitives/Banner';

/** Over saved data that could not be read again: why, and from when it is. */
export function StaleBanner({ query }: { query: UseQueryResult }) {
  // `failureReason` is there from the first failed try, `error` only after the last one.
  const cause = query.error ?? query.failureReason;
  if (cause === null || query.dataUpdatedAt === 0) return null;
  const why = toApiError(cause).code === 'network' ? 'Offline.' : 'Couldn’t refresh.';
  const saved = formatDate(new Date(query.dataUpdatedAt).toISOString(), 'minute');
  return <Banner icon={CloudOff} message={`${why} Showing what was saved ${saved}.`} />;
}
