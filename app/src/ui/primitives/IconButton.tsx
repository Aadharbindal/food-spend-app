import type { LucideIcon } from 'lucide-react-native';
import { Pressable, StyleSheet } from 'react-native';

import { alpha, tokens } from '../tokens';
import { Icon } from './Icon';
import { dimmed } from './pressed';

export type IconButtonProps = {
  icon: LucideIcon;
  /** What it does, for screen readers. */
  label: string;
  onPress: () => void;
  disabled?: boolean;
  /** What it lies on: a sheet is dark already, so there the button is lighter than it. */
  on?: 'photo' | 'sheet';
};

/** A round button with only an icon, dark enough to read over a photo. */
export function IconButton({
  icon,
  label,
  onPress,
  disabled = false,
  on = 'photo',
}: IconButtonProps) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled }}
      // No ripple: on Android a borderless one replaces the background.
      style={(state) => [styles.button, styles[on], dimmed(state)]}
    >
      <Icon icon={icon} color={disabled ? 'dim' : 'bone'} />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    width: tokens.size.touchTarget,
    height: tokens.size.touchTarget,
    borderRadius: tokens.radius.pill,
    alignItems: 'center',
    justifyContent: 'center',
  },
  photo: { backgroundColor: alpha(tokens.color.black, 0.55) },
  sheet: {
    backgroundColor: alpha(tokens.color.white, 0.08),
    borderWidth: tokens.size.hairline,
    borderColor: alpha(tokens.color.white, 0.1),
  },
});
