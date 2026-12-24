import { Canvas, LinearGradient, RoundedRect, vec } from '@shopify/react-native-skia';
import { useState } from 'react';
import { StyleSheet, View, type LayoutChangeEvent } from 'react-native';

/** A gradient direction as fractions of the box: (0,0) is top-left, (1,1) bottom-right. */
export type GradientDirection = { from: [number, number]; to: [number, number] };

/** Top to bottom. */
export const VERTICAL: GradientDirection = { from: [0, 0], to: [0, 1] };
/** Left to right. */
export const HORIZONTAL: GradientDirection = { from: [0, 0], to: [1, 0] };
/** CSS `linear-gradient(160deg, ...)`, the glass cards' angle: mostly downwards, a little right. */
export const GLASS: GradientDirection = { from: [0.33, 0], to: [0.67, 1] };
/** CSS `linear-gradient(145deg, ...)`, the reward tile's angle. */
export const DIAGONAL: GradientDirection = { from: [0.2, 0], to: [0.8, 1] };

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
  const [size, setSize] = useState({ width: 0, height: 0 });
  const onLayout = (event: LayoutChangeEvent) => {
    const { width, height } = event.nativeEvent.layout;
    setSize({ width, height });
  };
  const { width, height } = size;
  return (
    <View
      style={StyleSheet.absoluteFill}
      onLayout={onLayout}
      pointerEvents="none"
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      {width > 0 && height > 0 && (
        <Canvas style={StyleSheet.absoluteFill}>
          <RoundedRect x={0} y={0} width={width} height={height} r={radius}>
            <LinearGradient
              start={vec(direction.from[0] * width, direction.from[1] * height)}
              end={vec(direction.to[0] * width, direction.to[1] * height)}
              colors={colors}
              positions={positions}
            />
          </RoundedRect>
        </Canvas>
      )}
    </View>
  );
}
