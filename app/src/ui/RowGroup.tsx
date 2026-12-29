import type { ReactNode } from 'react';
import { View } from 'react-native';

import { Text } from './primitives/Text';

/** Rows that belong together, under what they are about. */
export function RowGroup({ title, children }: { title: string; children: ReactNode }) {
  return (
    <View>
      <Text variant="small" weight="semibold" tone="muted" accessibilityRole="header">
        {title}
      </Text>
      {children}
    </View>
  );
}
