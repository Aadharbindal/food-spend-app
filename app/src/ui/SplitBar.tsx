import { StyleSheet, View } from 'react-native';

import { formatMoney } from '@/lib/format';

import { Text } from './primitives/Text';
import { tokens } from './tokens';

/** One part of a sum, in paise. One that was taken off the others is below zero. */
export type SplitPart = { name: string; total: number; colour: string };

/**
 * What a sum is made of: one flat bar, round only at its two ends, and each part under it in
 * rupees. The bar is the full price: what was taken off has its share at the end, and the others
 * fill the rest.
 */
export function SplitBar({ parts }: { parts: readonly SplitPart[] }) {
  const shown = parts.filter(({ total }) => total !== 0);
  if (shown.length === 0) return null;
  const full = shown.reduce((sum, { total }) => sum + Math.max(0, total), 0);
  const off = shown.reduce((sum, { total }) => sum + Math.max(0, -total), 0);
  const kept = full === 0 ? 0 : 1 - Math.min(1, off / full);
  const lengthOf = (total: number) =>
    total > 0 ? total * kept : full === 0 ? -total : Math.min(-total, full);
  return (
    <View>
      <View
        testID="split-bar"
        style={styles.bar}
        accessibilityElementsHidden
        importantForAccessibility="no-hide-descendants"
      >
        {shown.map(({ name, total, colour }) => (
          <View key={name} style={{ flexGrow: lengthOf(total), backgroundColor: colour }} />
        ))}
      </View>
      {shown.map(({ name, total, colour }) => {
        const amount = formatMoney(total);
        return (
          <View key={name} accessible accessibilityLabel={`${name}, ${amount}`} style={styles.part}>
            <View style={[styles.swatch, { backgroundColor: colour }]} />
            <Text style={styles.name}>{name}</Text>
            <Text variant="h3" tabular>
              {amount}
            </Text>
          </View>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  bar: {
    flexDirection: 'row',
    gap: tokens.size.splitBar.gap,
    height: tokens.size.splitBar.thick,
    marginBottom: tokens.space.xs,
    borderRadius: tokens.radius.pill,
    overflow: 'hidden',
  },
  part: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.sm,
    minHeight: tokens.size.pill,
  },
  swatch: {
    width: tokens.size.splitBar.swatch,
    height: tokens.size.splitBar.swatch,
    borderRadius: tokens.radius.xs / 2,
  },
  name: { flex: 1 },
});
