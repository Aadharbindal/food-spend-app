import { Check } from 'lucide-react-native';
import { Pressable, StyleSheet, View } from 'react-native';

import { tokens } from '../tokens';
import { Icon } from './Icon';
import { dimmed } from './pressed';
import { Text } from './Text';

export type CheckboxProps = {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
};

/** A tick box with its label. The whole row takes the tap. */
export function Checkbox({ label, checked, onChange }: CheckboxProps) {
  return (
    <Pressable
      onPress={() => onChange(!checked)}
      accessibilityRole="checkbox"
      accessibilityLabel={label}
      accessibilityState={{ checked }}
      style={(state) => [styles.row, dimmed(state)]}
    >
      <View style={[styles.box, checked && styles.ticked]}>
        {checked && <Icon icon={Check} size="small" color="onEmerald" />}
      </View>
      <Text style={styles.label}>{label}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.md,
    minHeight: tokens.size.touchTarget,
    // Only seen when large text wraps: keeps the lines off the next control.
    paddingVertical: tokens.space.xs,
  },
  box: {
    width: tokens.size.checkbox,
    height: tokens.size.checkbox,
    borderRadius: tokens.radius.xs,
    borderWidth: tokens.size.hairline,
    borderColor: tokens.color.muted,
    alignItems: 'center',
    justifyContent: 'center',
  },
  ticked: { backgroundColor: tokens.color.emerald, borderColor: tokens.color.emerald },
  label: { flex: 1 },
});
