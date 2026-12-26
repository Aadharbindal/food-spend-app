import { StyleSheet, View } from 'react-native';

import { alpha, tokens } from '../tokens';

/** The emerald light from above the page, behind its content. Decoration. */
export function Glow() {
  return <View style={styles.glow} pointerEvents="none" accessibilityElementsHidden />;
}

const { emerald } = tokens.color;

const styles = StyleSheet.create({
  glow: {
    position: 'absolute',
    top: -tokens.size.glow * 0.4,
    left: 0,
    right: 0,
    height: tokens.size.glow,
    backgroundImage: `radial-gradient(ellipse closest-side at 50% 50%, ${alpha(emerald, 0.13)}, ${alpha(emerald, 0)})`,
  },
});
