import { useState } from 'react';
import { RefreshControl } from 'react-native';

import { tokens } from '@/ui/tokens';

/**
 * Pull to refresh over `read`, which never rejects (as a query's `refetch`): the `refreshControl` of
 * a list. The spinner shows only for a pull, not when the app reads again by itself.
 *
 * Do not add `progressViewOffset`: on Android it is applied again when `refreshing` changes, and
 * applying it stops the spinner while the read still runs (seen on a phone, React Native 0.88).
 */
export function usePullToRefresh(read: () => Promise<unknown>) {
  const [refreshing, setRefreshing] = useState(false);
  const onRefresh = () => {
    setRefreshing(true);
    void read().then(() => setRefreshing(false));
  };
  return (
    <RefreshControl
      refreshing={refreshing}
      onRefresh={onRefresh}
      colors={[tokens.color.emerald]}
      progressBackgroundColor={tokens.color.sheetFrom}
    />
  );
}
