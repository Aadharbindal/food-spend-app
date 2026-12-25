import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';

import { tokens } from '../tokens';
import { useLayoutSize } from '../useLayoutSize';

/**
 * The neutral tile for a dish no photo fits: an empty plate seen from above on graphite, never a
 * guessed photo. Fills its parent. Plain views, not a canvas: a long list shows many of them.
 */
export function PlainPlate() {
  const [{ width, height }, onLayout] = useLayoutSize();
  const size = Math.min(width, height);
  return (
    <View
      testID="plain-plate"
      style={[StyleSheet.absoluteFill, styles.centred, styles.tile]}
      onLayout={onLayout}
    >
      {size > 0 && (
        <Disc size={size} color={tokens.color.plateEdge}>
          <Disc size={size * 0.56} color={tokens.color.plateRim}>
            <Disc size={size * 0.52} color={tokens.color.plate} />
          </Disc>
        </Disc>
      )}
    </View>
  );
}

function Disc({ size, color, children }: { size: number; color: string; children?: ReactNode }) {
  return (
    <View
      style={[styles.centred, styles.disc, { width: size, height: size, backgroundColor: color }]}
    >
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  centred: { alignItems: 'center', justifyContent: 'center' },
  tile: { backgroundColor: tokens.color.graphite },
  disc: { borderRadius: tokens.radius.pill },
});
