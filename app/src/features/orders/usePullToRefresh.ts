import { useState } from 'react';

/**
 * Pull to refresh over `read`, which never rejects (as a query's `refetch`). The spinner shows only
 * for a pull, not when the app reads again by itself.
 */
export function usePullToRefresh(read: () => Promise<unknown>) {
  const [refreshing, setRefreshing] = useState(false);
  const onRefresh = () => {
    setRefreshing(true);
    void read().then(() => setRefreshing(false));
  };
  return { refreshing, onRefresh };
}
