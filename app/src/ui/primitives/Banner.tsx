import type { LucideIcon } from 'lucide-react-native';
import { StyleSheet } from 'react-native';
import Animated, { useAnimatedStyle } from 'react-native-reanimated';

import { useEntrance } from '../motion/presets';
import { tokens } from '../tokens';
import { TONES, type Tone } from '../tones';
import { Icon } from './Icon';
import { Text } from './Text';

export type BannerProps = {
  message: string;
  /** `neutral`: offline and other notices; `fee`: something needs the user's check. */
  tone?: Extract<Tone, 'neutral' | 'fee'>;
  icon?: LucideIcon;
};

/** How far (dp) the banner drops in from. */
const DROP_FROM = 14;

/**
 * A one-line notice at the top of a screen (v3 `.offline`): "You're offline", "Check this
 * order". It drops in, and screen readers hear it when it appears.
 */
export function Banner({ message, tone = 'neutral', icon }: BannerProps) {
  const shown = useEntrance('slow');
  const drop = useAnimatedStyle(() => ({
    opacity: shown.value,
    transform: [{ translateY: (shown.value - 1) * DROP_FROM }],
  }));
  const colours = TONES[tone];
  return (
    <Animated.View
      accessible
      accessibilityRole="alert"
      accessibilityLiveRegion="polite"
      style={[styles.banner, { backgroundColor: colours.fill, borderColor: colours.border }, drop]}
    >
      {icon && <Icon icon={icon} size="small" color={colours.text} />}
      <Text variant="small" tone={colours.text} style={styles.message}>
        {message}
      </Text>
    </Animated.View>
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
  message: { flex: 1 },
});
