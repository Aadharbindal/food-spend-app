import type { ReactNode } from 'react';
import { StyleSheet, type StyleProp, type ViewStyle } from 'react-native';
import Animated, { useAnimatedStyle } from 'react-native-reanimated';

import { useGyroTilt } from '../motion/useGyroTilt';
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

/** Perspective distance (dp) for the tilt, as the v3 scene's CSS `perspective`. */
const PERSPECTIVE = 900;

/** A raised glass surface: a faint diagonal gradient and a hairline border. */
export function GlassCard({ children, tone = 'neutral', tilt = false, style }: GlassCardProps) {
  const { tiltX, tiltY } = useGyroTilt(tilt);
  const tiltStyle = useAnimatedStyle(() => ({
    transform: [
      { perspective: PERSPECTIVE },
      { rotateX: `${tiltX.value}deg` },
      { rotateY: `${tiltY.value}deg` },
    ],
  }));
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
