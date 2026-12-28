import {
  Circle,
  Group,
  Image,
  LinearGradient,
  RadialGradient,
  Rect,
  useImage,
  vec,
} from '@shopify/react-native-skia';
import { StyleSheet } from 'react-native';
import Animated, { useAnimatedStyle, useDerivedValue } from 'react-native-reanimated';

import { DensityCanvas } from '../DensityCanvas';
import { useVisualClock } from '../motion/useVisualClock';
import { alpha, tokens } from '../tokens';
import { useLayoutSize } from '../useLayoutSize';

const TABLE = require('../../../assets/visuals/table.webp');
const { most, shape, shine } = tokens.size.laidTable;
const { hover, pace, every, takes } = tokens.motion.laidTable;
const { emerald, white } = tokens.color;

/**
 * An empty plate with its fork and knife, floating a little; a light glides over them now and then,
 * and only over them. Decoration.
 */
export function LaidTable() {
  const [{ width, height }, onLayout] = useLayoutSize();
  const table = useImage(TABLE);
  const { ref, seconds } = useVisualClock();
  const floating = useAnimatedStyle(() => ({
    transform: [{ translateY: -hover * Math.sin(seconds.value * pace) }],
  }));
  // From left of the picture to right of it, then nothing until the next time.
  const light = useDerivedValue(() => {
    const way = Math.min(1, (seconds.value % every) / takes);
    const eased = way * way * (3 - 2 * way);
    return [{ translateX: -2 * shine + eased * (width + 4 * shine) }, { skewX: -0.35 }];
  });
  const tall = width * shape;
  const top = (height - tall) / 2;
  return (
    <Animated.View
      ref={ref}
      testID="laid-table"
      onLayout={onLayout}
      style={[styles.table, floating]}
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      {width > 0 && table && (
        <DensityCanvas style={StyleSheet.absoluteFill}>
          <Group origin={vec(width / 2, top + tall * 0.8)} transform={[{ scaleY: GLOW_FLAT }]}>
            <Circle cx={width / 2} cy={top + tall * 0.8} r={width / 2}>
              <RadialGradient
                c={vec(width / 2, top + tall * 0.8)}
                r={width / 2}
                colors={[alpha(emerald, 0.24), alpha(emerald, 0)]}
              />
            </Circle>
          </Group>
          <Group layer>
            <Image image={table} x={0} y={top} width={width} height={tall} />
            <Group transform={light} blendMode="srcATop">
              <Rect x={0} y={0} width={shine} height={height}>
                <LinearGradient
                  start={vec(0, 0)}
                  end={vec(shine, 0)}
                  colors={[alpha(white, 0), alpha(white, 0.5), alpha(white, 0)]}
                />
              </Rect>
            </Group>
          </Group>
        </DensityCanvas>
      )}
    </Animated.View>
  );
}

const GLOW_FLAT = 0.36;

const styles = StyleSheet.create({
  table: {
    width: '100%',
    maxWidth: most,
    aspectRatio: 1 / (shape + 0.18),
    alignSelf: 'center',
  },
});
