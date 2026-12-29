import { StyleSheet, View } from 'react-native';

import { GradientFill } from '@/ui/primitives/GradientFill';
import { Money } from '@/ui/primitives/Money';
import { Text } from '@/ui/primitives/Text';
import { alpha, tokens } from '@/ui/tokens';

export type SplitPart = { name: string; total: number; colour: string | undefined };

/** What a sum is made of: one glossy bar, and each part under it in rupees. */
export function SplitBar({ parts }: { parts: SplitPart[] }) {
  return (
    <View>
      <View
        style={styles.bar}
        accessibilityElementsHidden
        importantForAccessibility="no-hide-descendants"
      >
        {parts.map(({ name, total, colour }) => (
          <View key={name} style={{ flexGrow: Math.max(0, total), backgroundColor: colour }} />
        ))}
        <GradientFill colors={GLOSS} positions={GLOSS_AT} />
      </View>
      {parts.map(({ name, total, colour }) => (
        <View key={name} accessible style={styles.part}>
          <View style={[styles.swatch, { backgroundColor: colour }]} />
          <Text style={styles.name}>{name}</Text>
          <Money paise={total} size="md" />
        </View>
      ))}
    </View>
  );
}

/** Light along its upper half, shade at its foot. */
const GLOSS = [
  alpha(tokens.color.bone, 0.45),
  alpha(tokens.color.bone, 0),
  alpha(tokens.color.ink, 0.3),
];
const GLOSS_AT = [0, 0.5, 1];

const styles = StyleSheet.create({
  bar: {
    flexDirection: 'row',
    gap: tokens.space.xxs / 2,
    height: tokens.size.moneyBar.thick,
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
    width: tokens.size.swatch,
    height: tokens.size.swatch,
    borderRadius: tokens.radius.xs / 2,
  },
  name: { flex: 1 },
});
