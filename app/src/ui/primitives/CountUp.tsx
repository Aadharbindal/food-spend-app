import { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { useAnimatedReaction } from 'react-native-reanimated';
import { scheduleOnRN } from 'react-native-worklets';

import { useEntrance } from '../motion/presets';
import { useMotionPolicy } from '../motion/useMotionPolicy';
import { Text, type TextProps } from './Text';

export type CountUpProps = Omit<TextProps, 'children' | 'style' | 'tabular'> & {
  /** The number it ends on. */
  to: number;
  /** How a number is written, e.g. `formatMoney`. */
  format: (value: number) => string;
  /** Only multiples of this are shown on the way: 100 for paise, so that rupees count. */
  step?: number;
};

/**
 * A number that counts up once when it appears; with Reduce motion on it is there at once. The
 * final number, unseen, keeps its place, so nothing around it moves. Put it in an `accessible`
 * view whose label has the final number: a screen reader then says that, once.
 */
export function CountUp({ to, format, step = 1, ...text }: CountUpProps) {
  const { reduced } = useMotionPolicy();
  const progress = useEntrance('count');
  const [counted, setCounted] = useState(0);
  useAnimatedReaction(
    () => (progress.value >= 1 ? to : Math.floor((to * progress.value) / step) * step),
    (now, before) => {
      if (now !== before) scheduleOnRN(setCounted, now);
    },
  );
  return (
    <View>
      <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
        <Text {...text} tabular style={styles.place}>
          {format(to)}
        </Text>
      </View>
      <Text {...text} testID="count-up" tabular style={styles.count}>
        {format(reduced ? to : counted)}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  place: { opacity: 0 },
  count: { ...StyleSheet.absoluteFill, textAlign: 'center' },
});
