import { LinearGradient, RoundedRect, vec } from '@shopify/react-native-skia';
import { StyleSheet, View } from 'react-native';

import { DensityCanvas } from '../DensityCanvas';
import { useLayoutSize } from '../useLayoutSize';

/** A gradient direction as fractions of the box: (0,0) is top-left, (1,1) bottom-right. */
export type GradientDirection = { from: [number, number]; to: [number, number] };

/** Top to bottom. */
export const VERTICAL: GradientDirection = { from: [0, 0], to: [0, 1] };
/** Left to right. */
export const HORIZONTAL: GradientDirection = { from: [0, 0], to: [1, 0] };
/** CSS `linear-gradient(160deg, ...)`, the glass cards' angle: mostly downwards, a little right. */
export const GLASS: GradientDirection = { from: [0.33, 0], to: [0.67, 1] };

export type GradientFillProps = {
  colors: string[];
  /** Where each colour sits, 0-1; spread evenly when left out. */
  positions?: number[];
  direction?: GradientDirection;
  radius?: number;
};

/**
 * A Skia gradient that fills its parent (absolutely positioned, behind the content). It measures
 * itself first, so it draws nothing on the very first frame. Hidden from screen readers.
 */
export function GradientFill({
  colors,
  positions,
  direction = VERTICAL,
  radius = 0,
}: GradientFillProps) {
  const [{ width, height }, onLayout] = useLayoutSize();
  return (
    <View
      testID="gradient-fill"
      style={StyleSheet.absoluteFill}
      onLayout={onLayout}
      pointerEvents="none"
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      {width > 0 && height > 0 && (
        <DensityCanvas style={StyleSheet.absoluteFill}>
          <RoundedRect x={0} y={0} width={width} height={height} r={radius}>
            <LinearGradient
              start={vec(direction.from[0] * width, direction.from[1] * height)}
              end={vec(direction.to[0] * width, direction.to[1] * height)}
              colors={colors}
              positions={positions}
            />
          </RoundedRect>
        </DensityCanvas>
      )}
    </View>
  );
}
