import { ChevronRight, type LucideIcon } from 'lucide-react-native';
import { StyleSheet, View } from 'react-native';

import { Icon } from './primitives/Icon';
import { PressableRow } from './primitives/PressableRow';
import { Text } from './primitives/Text';
import { tokens } from './tokens';

export type ActionRowProps = {
  icon?: LucideIcon;
  label: string;
  /** What there is to know before pressing it, one line each. */
  notes?: string[];
  onPress: () => void;
  /** Deletes something: red. */
  danger?: boolean;
  disabled?: boolean;
  busy?: boolean;
};

/** One of the lesser things to do on a page, or a line of the settings: a plain row. */
export function ActionRow({
  icon,
  label,
  notes = [],
  onPress,
  danger = false,
  disabled = false,
  busy = false,
}: ActionRowProps) {
  const blocked = disabled || busy;
  const colour = disabled ? 'muted' : danger ? 'red' : 'bone';
  return (
    <PressableRow
      onPress={onPress}
      disabled={blocked}
      accessibilityRole="button"
      accessibilityLabel={[label, ...notes].join(', ')}
      accessibilityState={{ disabled: blocked, busy }}
      style={styles.row}
    >
      {icon && <Icon icon={icon} color={colour} />}
      <View style={styles.text}>
        <Text weight="medium" tone={colour}>
          {label}
        </Text>
        {notes.map((note) => (
          <Text key={note} variant="small" tone="muted" tabular>
            {note}
          </Text>
        ))}
      </View>
      {!danger && !disabled && <Icon icon={ChevronRight} color="muted" />}
    </PressableRow>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.md,
    minHeight: tokens.size.field,
    paddingVertical: tokens.space.sm,
    borderBottomWidth: tokens.size.hairline,
    borderColor: tokens.color.glassBorder,
  },
  text: { flex: 1 },
});
