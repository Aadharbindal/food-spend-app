import type { LucideIcon } from 'lucide-react-native';
import { StyleSheet, View } from 'react-native';

import { tokens } from '../tokens';
import { TONES, type Tone } from '../tones';
import { Icon } from './Icon';
import { Text } from './Text';

export type ChipProps = {
  label: string;
  /** `saving`: done or good news; `fee`: fees, a warning, a check needed; `neutral`: busy, info. */
  tone?: Tone;
  icon?: LucideIcon;
  /** Digits in the label line up (amounts, percentages). */
  tabular?: boolean;
};

/** A small status pill: "+18% vs Nov", "Check", "Saved". */
export function Chip({ label, tone = 'neutral', icon: Glyph, tabular = false }: ChipProps) {
  const colours = TONES[tone];
  return (
    <View style={[styles.chip, { backgroundColor: colours.fill }]}>
      {Glyph && <Icon icon={Glyph} size="small" color={colours.text} />}
      <Text variant="caption" weight="semibold" tone={colours.text} tabular={tabular}>
        {label}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  chip: {
    flexDirection: 'row',
    alignItems: 'center',
    alignSelf: 'flex-start',
    gap: tokens.space.xxs,
    paddingHorizontal: tokens.space.sm,
    paddingVertical: tokens.space.xxs,
    borderRadius: tokens.radius.pill,
  },
});
