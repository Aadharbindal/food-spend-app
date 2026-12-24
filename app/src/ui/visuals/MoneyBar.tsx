import { Canvas, Group, Path, Rect } from '@shopify/react-native-skia';
import { useState, type ReactNode } from 'react';
import { StyleSheet, View, type LayoutChangeEvent } from 'react-native';
import Animated, { useAnimatedStyle, type SharedValue } from 'react-native-reanimated';

import { useEntrance } from '../motion/presets';
import { GradientFill, HORIZONTAL } from '../primitives/GradientFill';
import { Money, type MoneyTone } from '../primitives/Money';
import { Text } from '../primitives/Text';
import { alpha, tokens } from '../tokens';
import { moneyBarGeometry, type MoneyParts } from './geometry';

export type MoneyBarProps = MoneyParts;

/** Hatch stripes: the stripe width and the period (dp), at 45°. */
const STRIPE = 3;
const STRIPE_PERIOD = 6;

/** Diagonal emerald stripes on ink: the part of a bill a discount took off. */
function Hatch() {
  const [size, setSize] = useState({ width: 0, height: 0 });
  const onLayout = (event: LayoutChangeEvent) => {
    const { width, height } = event.nativeEvent.layout;
    setSize({ width, height });
  };
  const { width, height } = size;
  let stripes = '';
  for (let x = -height; x < width + height; x += STRIPE_PERIOD) {
    stripes += `M${x} ${height} L${x + height} 0 `;
  }
  return (
    <View style={StyleSheet.absoluteFill} onLayout={onLayout} pointerEvents="none">
      {width > 0 && (
        <Canvas style={StyleSheet.absoluteFill}>
          <Group clip={{ x: 0, y: 0, width, height }}>
            <Rect x={0} y={0} width={width} height={height} color={alpha(tokens.color.ink, 0.9)} />
            <Path
              path={stripes}
              style="stroke"
              strokeWidth={STRIPE}
              color={alpha(tokens.color.emerald, 0.9)}
            />
          </Group>
        </Canvas>
      )}
    </View>
  );
}

type SegmentKey = 'food' | 'fees' | 'tax';

const SEGMENT: Record<SegmentKey, { label: string; tone: MoneyTone; fill: string }> = {
  food: { label: 'Food', tone: 'default', fill: tokens.color.emerald },
  fees: { label: 'Fees', tone: 'fee', fill: tokens.color.red },
  tax: { label: 'Tax', tone: 'default', fill: tokens.color.slate },
};

function Segment({ segment, share, order }: { segment: SegmentKey; share: number; order: number }) {
  const grown = useEntrance('count', { delay: order * tokens.motion.stagger.barSegment });
  const grow = useAnimatedStyle(() => ({ transform: [{ scaleX: grown.value }] }));
  return (
    <Animated.View
      testID={`money-bar-${segment}`}
      style={[
        styles.segment,
        { width: `${share * 100}%`, backgroundColor: SEGMENT[segment].fill },
        grow,
      ]}
    >
      {segment === 'food' && (
        <GradientFill
          colors={[tokens.color.emeraldDeep, tokens.color.emeraldLight]}
          direction={HORIZONTAL}
        />
      )}
    </Animated.View>
  );
}

function DiscountOverlay({ share, shown }: { share: number; shown: SharedValue<number> }) {
  const fade = useAnimatedStyle(() => ({ opacity: shown.value }));
  return (
    <Animated.View
      testID="money-bar-discount"
      style={[styles.discount, { width: `${share * 100}%` }, fade]}
    >
      <Hatch />
    </Animated.View>
  );
}

function LegendRow({
  swatch,
  label,
  paise,
  tone,
}: {
  swatch: ReactNode;
  label: string;
  paise: number;
  tone: MoneyTone;
}) {
  return (
    <View style={styles.legendRow}>
      <View style={styles.swatch}>{swatch}</View>
      <Text variant="small" tone="bone" style={styles.legendLabel}>
        {label}
      </Text>
      <Money paise={paise} size="sm" tone={tone} />
    </View>
  );
}

/**
 * Where every rupee of a bill went (approved Order mockup): food, fees and tax as shares of the
 * bill before the discount, growing in one after another, and the discount hatched over the end
 * of the bar. The legend below gives each part in rupees.
 */
export function MoneyBar({ food, fees, tax, discount }: MoneyBarProps) {
  const bar = moneyBarGeometry({ food, fees, tax, discount });
  const discountShown = useEntrance('slow', {
    delay: bar.segments.length * tokens.motion.stagger.barSegment + tokens.motion.duration.slow,
  });
  const amounts: Record<SegmentKey, number> = { food, fees, tax };
  return (
    <View>
      <View
        testID="money-bar"
        style={styles.bar}
        accessibilityElementsHidden
        importantForAccessibility="no-hide-descendants"
      >
        {bar.segments.map(({ key, share }, index) => (
          <Segment key={key} segment={key} share={share} order={index} />
        ))}
        {bar.discount && <DiscountOverlay share={bar.discount.share} shown={discountShown} />}
      </View>
      <View style={styles.legend}>
        {bar.segments.map(({ key }) => (
          <LegendRow
            key={key}
            swatch={
              <View style={[StyleSheet.absoluteFill, { backgroundColor: SEGMENT[key].fill }]} />
            }
            label={SEGMENT[key].label}
            paise={amounts[key]}
            tone={SEGMENT[key].tone}
          />
        ))}
        {bar.discount && (
          <LegendRow swatch={<Hatch />} label="Discount" paise={-discount} tone="saving" />
        )}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  bar: {
    flexDirection: 'row',
    height: tokens.size.moneyBar,
    borderRadius: tokens.radius.sm,
    overflow: 'hidden',
    backgroundColor: tokens.color.graphite,
  },
  segment: { height: '100%', transformOrigin: 'left', overflow: 'hidden' },
  discount: { position: 'absolute', top: 0, bottom: 0, right: 0 },
  legend: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    columnGap: tokens.space.md,
    rowGap: tokens.space.xs,
    marginTop: tokens.space.sm,
  },
  legendRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.xs,
    width: '46%',
    flexGrow: 1,
  },
  swatch: {
    width: tokens.size.swatch,
    height: tokens.size.swatch,
    borderRadius: tokens.radius.xs / 2,
    overflow: 'hidden',
  },
  legendLabel: { flex: 1 },
});
