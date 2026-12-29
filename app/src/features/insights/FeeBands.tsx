import { useMemo } from 'react';
import { View } from 'react-native';

import type { OrderListRow } from '@/features/orders/queries';
import { formatCount, formatPercent } from '@/lib/format';
import { feeBands } from '@/lib/insights';
import { SectionTitle } from '@/ui/SectionTitle';

import { bandName } from './insightsText';
import { ShareRow } from '@/ui/ShareRow';

/** How much of an order goes on fees when it is small, and when it is large. */
export function FeeBands({ orders }: { orders: OrderListRow[] }) {
  const bands = useMemo(() => feeBands(orders), [orders]);
  if (bands.length === 0) return null;
  const most = Math.max(...bands.map(({ share }) => share));
  if (most <= 0) return null;
  const small = bands[0]?.share === most && bands.at(-1)?.share !== most;
  return (
    <View>
      <SectionTitle>
        {small ? 'Small orders pay more in fees' : 'Fees by size of order'}
      </SectionTitle>
      {bands.map((band) => (
        <ShareRow
          key={band.from}
          name={bandName(band)}
          note={formatCount(band.times, 'order')}
          value={formatPercent(band.share)}
          valueTone={band.share === most ? 'red' : 'bone'}
          share={band.share / most}
          tone="fee"
        />
      ))}
    </View>
  );
}
