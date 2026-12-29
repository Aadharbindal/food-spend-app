import { View } from 'react-native';

import { formatMoney } from '@/lib/format';

import { ShareRow, type ShareTone } from './ShareRow';

/** One part of a sum, in paise. One that was taken off is below zero. */
export type Part = { name: string; total: number; tone: ShareTone };

/** What a sum is made of: each part in rupees, over a line as long as its share of the whole. */
export function PartRows({ parts, whole }: { parts: readonly Part[]; whole: number }) {
  return (
    <View>
      {parts.map(({ name, total, tone }) => (
        <ShareRow
          key={name}
          name={name}
          value={formatMoney(total)}
          share={whole > 0 ? Math.abs(total) / whole : 0}
          tone={tone}
        />
      ))}
    </View>
  );
}
