import { Canvas, Circle } from '@shopify/react-native-skia';
import { StyleSheet, View } from 'react-native';

import { tokens } from '../tokens';
import { useLayoutSize } from '../useLayoutSize';

/**
 * The neutral tile for a dish no photo fits: an empty plate seen from above on graphite, never a
 * guessed photo. Fills its parent.
 */
export function PlainPlate() {
  const [{ width, height }, onLayout] = useLayoutSize();
  const centre = { cx: width / 2, cy: height / 2 };
  const r = Math.min(width, height) / 2;
  return (
    <View testID="plain-plate" style={[StyleSheet.absoluteFill, styles.tile]} onLayout={onLayout}>
      {width > 0 && (
        <Canvas style={StyleSheet.absoluteFill}>
          <Circle {...centre} r={r} color={tokens.color.plateEdge} />
          <Circle {...centre} r={r * 0.56} color={tokens.color.plateRim} />
          <Circle {...centre} r={r * 0.52} color={tokens.color.plate} />
        </Canvas>
      )}
    </View>
  );
}

const styles = StyleSheet.create({ tile: { backgroundColor: tokens.color.graphite } });
