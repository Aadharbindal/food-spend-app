import { Canvas, Circle, Group } from '@shopify/react-native-skia';
import { useState } from 'react';
import { StyleSheet, View, type LayoutChangeEvent } from 'react-native';

import { tokens } from '../tokens';

/**
 * An empty plate seen from above, centred on (cx, cy) with outer radius r: the edge, a rim ring
 * and the well (v3 `.plain` and `.plate`). Shared by the neutral dish tile and the 3D plate.
 */
export function PlateRings({ cx, cy, r }: { cx: number; cy: number; r: number }) {
  return (
    <Group>
      <Circle cx={cx} cy={cy} r={r} color={tokens.color.plateEdge} />
      <Circle cx={cx} cy={cy} r={r * 0.56} color={tokens.color.plateRim} />
      <Circle cx={cx} cy={cy} r={r * 0.52} color={tokens.color.plate} />
    </Group>
  );
}

/**
 * The neutral tile for a dish no photo fits: a plain plate on graphite, never a guessed photo.
 * Fills its parent.
 */
export function PlainPlate() {
  const [size, setSize] = useState({ width: 0, height: 0 });
  const onLayout = (event: LayoutChangeEvent) => {
    const { width, height } = event.nativeEvent.layout;
    setSize({ width, height });
  };
  const { width, height } = size;
  return (
    <View testID="plain-plate" style={[StyleSheet.absoluteFill, styles.tile]} onLayout={onLayout}>
      {width > 0 && (
        <Canvas style={StyleSheet.absoluteFill}>
          <PlateRings cx={width / 2} cy={height / 2} r={Math.min(width, height) / 2} />
        </Canvas>
      )}
    </View>
  );
}

const styles = StyleSheet.create({ tile: { backgroundColor: tokens.color.graphite } });
