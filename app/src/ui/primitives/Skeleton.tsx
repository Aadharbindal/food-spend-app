import { useState } from 'react';
import { StyleSheet, View, type DimensionValue, type LayoutChangeEvent } from 'react-native';
import Animated, { useAnimatedStyle } from 'react-native-reanimated';

import { useLoop } from '../motion/presets';
import { alpha, tokens } from '../tokens';
import { GradientFill, HORIZONTAL } from './GradientFill';

/**
 * A highlight band sweeping left to right across its parent, forever (v3 `.sk` shimmer and the
 * `.ind` loading sweep). With Reduce motion on the band is not drawn: the parent's own colour is
 * the still state.
 */
export function Sweep({ color }: { color: string }) {
  const [width, setWidth] = useState(0);
  const progress = useLoop('shimmer', { still: -1 });
  const band = useAnimatedStyle(() => ({
    opacity: progress.value < 0 ? 0 : 1,
    transform: [{ translateX: (progress.value * 2 - 1) * width }],
  }));
  const onLayout = (event: LayoutChangeEvent) => setWidth(event.nativeEvent.layout.width);
  return (
    <View style={StyleSheet.absoluteFill} onLayout={onLayout} pointerEvents="none">
      <Animated.View style={[StyleSheet.absoluteFill, band]}>
        <GradientFill colors={[alpha(color, 0), color, alpha(color, 0)]} direction={HORIZONTAL} />
      </Animated.View>
    </View>
  );
}

export type SkeletonProps = {
  width: DimensionValue;
  height: number;
  radius?: keyof typeof tokens.radius;
};

/**
 * A loading placeholder in the shape of what is coming (never a stock spinner). Hidden from
 * screen readers: the screen announces that it is loading.
 */
export function Skeleton({ width, height, radius = 'sm' }: SkeletonProps) {
  return (
    <View
      testID="skeleton"
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
      style={[styles.base, { width, height, borderRadius: tokens.radius[radius] }]}
    >
      <Sweep color={tokens.color.skeletonHighlight} />
    </View>
  );
}

const styles = StyleSheet.create({
  base: { backgroundColor: tokens.color.skeleton, overflow: 'hidden' },
});
