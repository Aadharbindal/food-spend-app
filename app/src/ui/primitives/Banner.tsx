import type { LucideIcon } from 'lucide-react-native';
import { Pressable, StyleSheet } from 'react-native';
import Animated, { useAnimatedStyle } from 'react-native-reanimated';

import { useEntrance } from '../motion/presets';
import { tokens } from '../tokens';
import { TONES, type Tone } from '../tones';
import { Icon } from './Icon';
import { dimmed } from './pressed';
import { Text } from './Text';

export type BannerProps = {
  message: string;
  /** `neutral`: offline and other notices; `fee`: something needs the user's check. */
  tone?: Extract<Tone, 'neutral' | 'fee'>;
  icon?: LucideIcon;
  /**
   * Makes the whole banner one button, with this word underlined at its end. Screen readers then
   * find it, and do not announce every change of it.
   */
  action?: { label: string; onPress: () => void };
};

const DROP_FROM = tokens.motion.from.banner;

/**
 * A one-line notice at the top of a screen (v3 `.offline`): "You're offline", "Check this
 * order". It drops in, and screen readers hear it when it appears.
 */
export function Banner({ message, tone = 'neutral', icon, action }: BannerProps) {
  const shown = useEntrance('slow');
  const drop = useAnimatedStyle(() => ({
    opacity: shown.value,
    transform: [{ translateY: (shown.value - 1) * DROP_FROM }],
  }));
  const colours = TONES[tone];
  const spoken = {
    accessible: true,
    accessibilityRole: 'alert',
    accessibilityLiveRegion: 'polite',
  } as const;
  const banner = (
    <Animated.View
      {...(action === undefined && spoken)}
      style={[
        styles.banner,
        action && styles.pressable,
        { backgroundColor: colours.fill, borderColor: colours.border },
        drop,
      ]}
    >
      {icon && <Icon icon={icon} size="small" color={colours.text} />}
      <Text variant="small" tone={colours.text} style={styles.message}>
        {message}
      </Text>
      {action && (
        <Text variant="small" weight="medium" style={styles.action}>
          {action.label}
        </Text>
      )}
    </Animated.View>
  );
  if (action === undefined) return banner;
  return (
    <Pressable
      onPress={action.onPress}
      accessibilityRole="button"
      accessibilityLabel={`${message} ${action.label}`}
      style={dimmed}
    >
      {banner}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  banner: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.sm,
    paddingHorizontal: tokens.space.md,
    paddingVertical: tokens.space.sm,
    borderRadius: tokens.radius.md,
    borderWidth: tokens.size.hairline,
  },
  pressable: { minHeight: tokens.size.touchTarget },
  message: { flex: 1 },
  action: { textDecorationLine: 'underline' },
});
