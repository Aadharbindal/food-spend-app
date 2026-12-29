import { StyleSheet, View } from 'react-native';

import { alpha, tokens } from '../tokens';
import type { Daylight } from './daylight';

const { width, star, stars } = tokens.size.daylight;
const { near: moonlight } = tokens.color.daylight.moon;

export type PlateGlowProps = {
  light: Daylight;
  /** Where in its parent the light stands. */
  x: number;
  y: number;
};

/** The light of the day behind the plate on Home, with a few stars at night. Decoration. */
export function PlateGlow({ light: { near, far, night }, x, y }: PlateGlowProps) {
  const glow = [`${alpha(near, 0.95)} 0%`, `${alpha(far, 0.8)} 13%`, `${alpha(far, 0.34)} 34%`];
  const fading = [`${alpha(far, 0.09)} 64%`, `${alpha(far, 0)} 96%`];
  return (
    <View
      testID="plate-glow"
      style={[
        styles.light,
        { left: x - width / 2, top: y - width / 2 },
        {
          backgroundImage: `radial-gradient(circle closest-side at 50% 50%, ${[...glow, ...fading].join(', ')})`,
        },
      ]}
      pointerEvents="none"
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      {night &&
        stars.map(([left, top]) => <View key={left} style={[styles.star, { left, top }]} />)}
    </View>
  );
}

const styles = StyleSheet.create({
  light: { position: 'absolute', width, height: width },
  star: {
    position: 'absolute',
    width: star,
    height: star,
    borderRadius: tokens.radius.pill,
    backgroundColor: moonlight,
  },
});
