import { StyleSheet, useWindowDimensions, View } from 'react-native';

import { GradientFill, HORIZONTAL } from '@/ui/primitives/GradientFill';
import { PressableRow } from '@/ui/primitives/PressableRow';
import { Text, type TextTone } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

const { thick, least } = tokens.size.shareBar;
const FILLS = {
  saving: [tokens.color.emeraldDeep, tokens.color.emeraldLight],
  fee: [tokens.color.red, tokens.color.redLight],
  ...tokens.color.shareBar,
};
export type ShareTone = keyof typeof FILLS;

export type ShareRowProps = {
  name: string;
  note?: string;
  value: string;
  valueTone?: TextTone;
  /** How long its bar is, 0 to 1; left out, it has none. */
  share?: number;
  tone?: ShareTone;
  onPress?: () => void;
};

/** A name, an amount and how much of the whole that is; it may lead to more. */
export function ShareRow({
  name,
  note,
  value,
  valueTone,
  share,
  tone = 'saving',
  onPress,
}: ShareRowProps) {
  // Side by side, large text leaves a name no room: the amount goes under it.
  const stacked = useWindowDimensions().fontScale >= tokens.font.stackFrom;
  const label = [name, note, value].filter(Boolean).join(', ');
  const content = (
    <>
      <View style={!stacked && styles.beside}>
        <View style={!stacked && styles.name}>
          <Text variant="h3" numberOfLines={stacked ? 2 : 1}>
            {name}
          </Text>
          {note !== undefined && (
            <Text variant="small" tone="muted" tabular>
              {note}
            </Text>
          )}
        </View>
        <Text variant="h3" tone={valueTone} tabular>
          {value}
        </Text>
      </View>
      {share !== undefined && (
        <View style={styles.track}>
          {share > 0 && (
            <View style={[styles.fill, { width: `${Math.max(least, Math.min(1, share)) * 100}%` }]}>
              <GradientFill colors={FILLS[tone]} direction={HORIZONTAL} />
            </View>
          )}
        </View>
      )}
    </>
  );
  if (onPress === undefined) {
    return (
      <View accessible accessibilityLabel={label} style={styles.row}>
        {content}
      </View>
    );
  }
  return (
    <PressableRow
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={label}
      style={styles.row}
    >
      {content}
    </PressableRow>
  );
}

const styles = StyleSheet.create({
  row: {
    justifyContent: 'center',
    gap: tokens.space.xs,
    minHeight: tokens.size.touchTarget,
    paddingVertical: tokens.space.xs,
  },
  beside: { flexDirection: 'row', alignItems: 'center', gap: tokens.space.sm },
  name: { flex: 1 },
  track: {
    height: thick,
    borderRadius: tokens.radius.pill,
    overflow: 'hidden',
    backgroundColor: tokens.color.skeletonHighlight,
  },
  fill: { height: thick, borderRadius: tokens.radius.pill, overflow: 'hidden' },
});
