import { StyleSheet, View } from 'react-native';

/** Top to bottom. */
export const VERTICAL = 'to bottom';
/** Left to right. */
export const HORIZONTAL = 'to right';
/** The glass cards' angle: mostly downwards, a little right. */
export const GLASS = '160deg';

export type GradientFillProps = {
  colors: readonly string[];
  /** Where each colour sits, 0-1; spread evenly when left out. */
  positions?: number[];
  /** A CSS gradient direction. */
  direction?: typeof VERTICAL | typeof HORIZONTAL | typeof GLASS;
  radius?: number;
};

/**
 * A gradient that fills its parent (absolutely positioned, behind the content). The system draws it
 * together with the view: a Skia canvas could stay empty on a first start, and text on a photo
 * then lost the shade it needs. Hidden from screen readers.
 */
export function GradientFill({
  colors,
  positions,
  direction = VERTICAL,
  radius = 0,
}: GradientFillProps) {
  const stops = colors.map((color, index) => {
    const at = positions?.[index];
    return at === undefined ? color : `${color} ${at * 100}%`;
  });
  return (
    <View
      testID="gradient-fill"
      style={[
        StyleSheet.absoluteFill,
        {
          borderRadius: radius,
          backgroundImage: `linear-gradient(${direction}, ${stops.join(', ')})`,
        },
      ]}
      pointerEvents="none"
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    />
  );
}
