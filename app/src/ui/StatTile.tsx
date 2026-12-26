import { StyleSheet, View } from 'react-native';

import { GlassCard } from './primitives/GlassCard';
import { Text, type TextTone } from './primitives/Text';
import { tokens } from './tokens';

export type StatTileProps = { value: string; label: string; tone?: TextTone };

/** One number and what it is; several stand in a view with `statTiles`. */
export function StatTile({ value, label, tone = 'bone' }: StatTileProps) {
  return (
    <GlassCard style={styles.tile}>
      <View accessible>
        <Text variant="readingTitle" tone={tone} tabular>
          {value}
        </Text>
        <Text variant="small" tone="muted">
          {label}
        </Text>
      </View>
    </GlassCard>
  );
}

const styles = StyleSheet.create({
  tile: {
    flexGrow: 1,
    flexBasis: 0,
    minWidth: 'auto',
    paddingHorizontal: tokens.space.sm,
    paddingVertical: tokens.space.sm,
  },
});

/** The row they stand in: side by side; with large text they go under each other. */
export const statTiles = StyleSheet.create({
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: tokens.space.xs },
}).row;
