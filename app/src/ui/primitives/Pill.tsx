import { ChevronDown } from 'lucide-react-native';
import { Pressable, StyleSheet } from 'react-native';

import { tick } from '../haptics';
import { tokens } from '../tokens';
import { Icon } from './Icon';
import { dimmed } from './pressed';
import { Text } from './Text';

export type PillProps = {
  label: string;
  /** What pressing it does, for screen readers; the label comes first. */
  hint?: string;
  /** It narrows down what is shown now. */
  selected?: boolean;
  /** It opens a choice. */
  opens?: boolean;
  onPress: () => void;
};

/** A filter to press: which month, which order, only the large ones. */
export function Pill({ label, hint, selected = false, opens = false, onPress }: PillProps) {
  const colour = selected ? 'ink' : 'bone';
  return (
    <Pressable
      onPress={() => {
        tick();
        onPress();
      }}
      hitSlop={(tokens.size.touchTarget - tokens.size.pill) / 2}
      accessibilityRole="button"
      accessibilityLabel={hint === undefined ? label : `${label}, ${hint}`}
      accessibilityState={{ selected }}
      style={(state) => [styles.pill, selected && styles.selected, dimmed(state)]}
    >
      <Text variant="small" weight="semibold" tone={colour} numberOfLines={1}>
        {label}
      </Text>
      {opens && <Icon icon={ChevronDown} size="small" color={colour} />}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  pill: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.xxs,
    minHeight: tokens.size.pill,
    paddingHorizontal: tokens.space.sm,
    borderRadius: tokens.radius.pill,
    borderWidth: tokens.size.hairline,
    borderColor: tokens.color.glassBorder,
    backgroundColor: tokens.color.glassFrom,
  },
  selected: { backgroundColor: tokens.color.porcelain, borderColor: tokens.color.porcelain },
});
