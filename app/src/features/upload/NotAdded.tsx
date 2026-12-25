import { StyleSheet, View } from 'react-native';

import type { QueueItem } from '@/lib/uploadQueue';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

import { notAddedTitle, rowText } from './uploadText';

/** As many as are named here; the upload screen has them all. */
const SHOWN = 3;

/** The files of the batch that could not be added, and why. */
export function NotAdded({ items }: { items: readonly QueueItem[] }) {
  const more = items.length - SHOWN;
  return (
    <GlassCard tone="fee">
      <View style={styles.list}>
        <Text variant="h3" accessibilityRole="header">
          {notAddedTitle(items.length)}
        </Text>
        {items.slice(0, SHOWN).map((item) => (
          <View key={item.id} accessible>
            <Text weight="medium" numberOfLines={1}>
              {item.name}
            </Text>
            <Text variant="small" tone="redOnTint">
              {rowText(item, undefined).status}
            </Text>
          </View>
        ))}
        {more > 0 && <Text variant="small" tone="muted">{`and ${more} more`}</Text>}
      </View>
    </GlassCard>
  );
}

const styles = StyleSheet.create({
  list: { gap: tokens.space.sm, padding: tokens.space.md },
});
