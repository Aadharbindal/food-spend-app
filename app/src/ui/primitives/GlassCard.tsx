import type { ReactNode } from 'react';
import { StyleSheet, type StyleProp, type ViewStyle } from 'react-native';
import Animated from 'react-native-reanimated';

import { useTiltStyle } from '../motion/useTiltStyle';
import { tokens } from '../tokens';
import { TONES, type Tone } from '../tones';
import { GLASS, GradientFill } from './GradientFill';

export type GlassCardProps = {
  children?: ReactNode;
  tone?: Tone;
  /** A hero card follows the phone's tilt (gyroscope, only when the motion policy allows). */
  tilt?: boolean;
  style?: StyleProp<ViewStyle>;
};

/** A raised glass surface: a faint diagonal gradient and a hairline border. */
export function GlassCard({ children, tone = 'neutral', tilt = false, style }: GlassCardProps) {
  const tiltStyle = useTiltStyle(tilt);
  const colours = TONES[tone];
  return (
    <Animated.View style={[styles.card, { borderColor: colours.border }, tilt && tiltStyle, style]}>
      <GradientFill colors={colours.glass} direction={GLASS} radius={tokens.radius.xl} />
      {children}
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  card: {
    borderRadius: tokens.radius.xl,
    borderWidth: tokens.size.hairline,
    overflow: 'hidden',
  },
});
