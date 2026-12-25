import type { LucideIcon } from 'lucide-react-native';
import { Pressable, StyleSheet } from 'react-native';

import { alpha, tokens } from '../tokens';
import { Icon } from './Icon';

export type IconButtonProps = {
  icon: LucideIcon;
  /** What it does, for screen readers. */
  label: string;
  onPress: () => void;
  disabled?: boolean;
};

/** A round button with only an icon, dark enough to read over a photo. */
export function IconButton({ icon, label, onPress, disabled = false }: IconButtonProps) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled }}
      android_ripple={RIPPLE}
      style={styles.button}
    >
      <Icon icon={icon} color={disabled ? 'dim' : 'bone'} />
    </Pressable>
  );
}

const RIPPLE = { color: alpha(tokens.color.white, 0.16), borderless: true };

const styles = StyleSheet.create({
  button: {
    width: tokens.size.touchTarget,
    height: tokens.size.touchTarget,
    borderRadius: tokens.radius.pill,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: alpha(tokens.color.black, 0.55),
  },
});
