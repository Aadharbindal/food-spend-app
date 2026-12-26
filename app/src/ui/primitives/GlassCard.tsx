import type { ReactNode } from 'react';
import { StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';

import { tokens } from '../tokens';
import { TONES, type Tone } from '../tones';
import { GLASS, GradientFill } from './GradientFill';

export type GlassCardProps = {
  children?: ReactNode;
  tone?: Tone;
  style?: StyleProp<ViewStyle>;
};

/** A raised glass surface: a faint diagonal gradient and a hairline border. */
export function GlassCard({ children, tone = 'neutral', style }: GlassCardProps) {
  const colours = TONES[tone];
  return (
    <View style={[styles.card, { borderColor: colours.border }, style]}>
      <GradientFill colors={colours.glass} direction={GLASS} radius={tokens.radius.xl} />
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    borderRadius: tokens.radius.xl,
    borderWidth: tokens.size.hairline,
    overflow: 'hidden',
  },
});
