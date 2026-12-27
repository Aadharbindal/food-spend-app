import { Fill, Shader } from '@shopify/react-native-skia';
import { useCallback, useState } from 'react';
import {
  Pressable,
  StyleSheet,
  useWindowDimensions,
  View,
  type GestureResponderEvent,
} from 'react-native';
import { useDerivedValue } from 'react-native-reanimated';

import { formatMoney } from '@/lib/format';

import { useEntrance } from '../motion/presets';
import { DensityCanvas } from '../DensityCanvas';
import { Text } from '../primitives/Text';
import { tokens } from '../tokens';
import { useLayoutSize } from '../useLayoutSize';
import { MONEY_PARTS, moneyBarGeometry, partAt, type MoneyPart, type MoneyParts } from './geometry';
import { moneyBarEffect, unitRgba } from './shaders';

export type MoneyBarProps = MoneyParts & {
  /** The part that stands out. Without it the bar keeps its own choice, fees first. */
  selected?: MoneyPart;
  /** A part was tapped, on the bar or in the legend. */
  onSelect?: (part: MoneyPart) => void;
};

const colours = tokens.color.moneyBar;
const PART: Record<MoneyPart, { label: string; swatch: string }> = {
  food: { label: 'Food', swatch: colours.food },
  fees: { label: 'Fees', swatch: tokens.color.red },
  tax: { label: 'Tax', swatch: colours.tax },
  discount: { label: 'Discount', swatch: tokens.color.emerald },
};
/** The bar's colours as the shader takes them. */
const PAINT = {
  food: unitRgba(PART.food.swatch),
  fees: unitRgba(PART.fees.swatch),
  tax: unitRgba(PART.tax.swatch),
  discount: unitRgba(PART.discount.swatch),
};

/**
 * Where every rupee of a bill went: one slim bar of food, fees and tax with the discount striped at
 * its end. The picked part is brighter than the others. The legend gives each part in
 * rupees and does the same for screen readers, which skip the drawing.
 */
export function MoneyBar({ food, fees, tax, discount, selected, onSelect }: MoneyBarProps) {
  const [{ width, height }, onLayout] = useLayoutSize();
  // One screen pixel in dp: how soft the shader makes its edges.
  const pixel = 1 / useWindowDimensions().scale;
  const [own, setOwn] = useState<MoneyPart>('fees');
  const picked = selected ?? own;
  const pick = useCallback(
    (part: MoneyPart) => {
      setOwn(part);
      onSelect?.(part);
    },
    [onSelect],
  );

  const amounts: MoneyParts = { food, fees, tax, discount };
  const ends = moneyBarGeometry(amounts);
  const grown = useEntrance('count');
  const uniforms = useDerivedValue(() => ({
    R: [width, height],
    px: pixel,
    thick: tokens.size.moneyBar.thick,
    ends: ends.map((end) => end * grown.value),
    pick: MONEY_PARTS.indexOf(picked),
    ...PAINT,
  }));
  const tap = ({ nativeEvent }: GestureResponderEvent) => {
    const part = width > 0 ? partAt(ends, nativeEvent.locationX / width) : null;
    if (part) pick(part);
  };

  return (
    <View>
      <Pressable
        testID="money-bar"
        onPress={tap}
        onLayout={onLayout}
        style={styles.bar}
        accessible={false}
        accessibilityElementsHidden
        importantForAccessibility="no-hide-descendants"
      >
        {width > 0 && (
          <DensityCanvas style={StyleSheet.absoluteFill} pointerEvents="none">
            <Fill>
              <Shader source={moneyBarEffect} uniforms={uniforms} />
            </Fill>
          </DensityCanvas>
        )}
      </Pressable>
      <View style={styles.legend}>
        {MONEY_PARTS.filter((part) => part !== 'discount' || discount > 0).map((part) => {
          const { label, swatch } = PART[part];
          const amount = formatMoney(part === 'discount' ? -discount : amounts[part]);
          return (
            <Pressable
              key={part}
              onPress={() => pick(part)}
              accessibilityRole="button"
              accessibilityLabel={`${label} ${amount}`}
              accessibilityState={{ selected: part === picked }}
              style={[styles.part, part !== picked && styles.quiet]}
            >
              <View style={styles.name}>
                <View style={[styles.swatch, { backgroundColor: swatch }]} />
                <Text variant="small" tone="muted">
                  {label}
                </Text>
              </View>
              <Text variant="h3" tabular>
                {amount}
              </Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  bar: { height: tokens.size.moneyBar.height },
  legend: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'space-between',
    columnGap: tokens.space.sm,
    rowGap: tokens.space.xs,
    marginTop: tokens.space.xs,
  },
  part: { minHeight: tokens.size.touchTarget, minWidth: tokens.size.touchTarget },
  /** Quieter than the picked part, and still over 4.5:1 for the muted label. */
  quiet: { opacity: tokens.color.opacity.notPicked },
  name: { flexDirection: 'row', alignItems: 'center', gap: tokens.space.xxs * 1.5 },
  swatch: {
    width: tokens.size.swatch,
    height: tokens.size.swatch,
    borderRadius: tokens.radius.xs / 2,
  },
});
