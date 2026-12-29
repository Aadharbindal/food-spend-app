import { Check } from 'lucide-react-native';
import { StyleSheet, View } from 'react-native';

import { tick } from '@/ui/haptics';
import { Icon } from '@/ui/primitives/Icon';
import { PressableRow } from '@/ui/primitives/PressableRow';
import { Text } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';

export type PickListProps<Value> = {
  title: string;
  options: readonly { value: Value; label: string; amount?: string }[];
  selected: Value;
  onPick: (value: Value) => void;
};

/** In a sheet: one of a few. */
export function PickList<Value extends string | null>({
  title,
  options,
  selected,
  onPick,
}: PickListProps<Value>) {
  return (
    <View>
      <SectionTitle>{title}</SectionTitle>
      {options.map(({ value, label, amount }) => (
        <PressableRow
          key={value}
          onPress={() => {
            tick();
            onPick(value);
          }}
          accessibilityRole="radio"
          accessibilityLabel={amount === undefined ? label : `${label}, ${amount}`}
          accessibilityState={{ checked: value === selected }}
          style={styles.row}
        >
          <Text weight="medium" numberOfLines={1} style={styles.label}>
            {label}
          </Text>
          {amount !== undefined && (
            <Text tone="muted" tabular>
              {amount}
            </Text>
          )}
          <View style={styles.mark}>
            {value === selected && <Icon icon={Check} color="emerald" />}
          </View>
        </PressableRow>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.sm,
    minHeight: tokens.size.field,
  },
  label: { flex: 1 },
  /** As wide with the mark as without, so the amounts stand under each other. */
  mark: { width: tokens.size.icon.medium, alignItems: 'flex-end' },
});
