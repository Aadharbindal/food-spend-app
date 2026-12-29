import {
  Atlas,
  FilterMode,
  MipmapMode,
  rect,
  useImage,
  useRSXformBuffer,
  type SkImage,
} from '@shopify/react-native-skia';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Pressable,
  StyleSheet,
  View,
  type AccessibilityActionEvent,
  type GestureResponderEvent,
} from 'react-native';
import { useSharedValue, withTiming } from 'react-native-reanimated';

import { formatMoney, formatMoneyShort, formatMonthShort, formatRupees } from '@/lib/format';
import type { Summary } from '@/lib/summary';

import { DensityCanvas } from '../DensityCanvas';
import { tick } from '../haptics';
import { timing, useEntrance } from '../motion/presets';
import { useHorizontalPan } from '../motion/useHorizontalPan';
import { useMotionPolicy } from '../motion/useMotionPolicy';
import { Text } from '../primitives/Text';
import { tokens } from '../tokens';
import { useLayoutSize } from '../useLayoutSize';
import { plateStacks, shareAt, shareX } from './geometry';
import { describeSpendChart } from './SpendChart';

export type SpendPlatesProps = {
  /** Oldest first, as `Summary.months`. */
  months: Summary['months'];
  /** The monthly average (paise), told to screen readers. */
  average: number | null;
  /** The month picked, as an index into `months`; null lights them all. */
  picked: number | null;
  /** The month under a finger that slides along; null once it is let go. */
  onScrub: (index: number | null) => void;
  /** The month tapped, or the one a sliding finger was let go on. */
  onPick: (index: number) => void;
};

const { plates: size } = tokens.size;
const { plates: motion } = tokens.motion;
const PLATE = require('../../../assets/visuals/plate.webp');
const PICKED = require('../../../assets/visuals/plate-picked.webp');
const SMOOTH = { filter: FilterMode.Linear, mipmap: MipmapMode.Linear };

/**
 * The months on Home as stacks of plates, each plate worth the same: the higher, the more was spent.
 * The month picked is emerald. A tap picks a month; sliding along passes over them and picks the one
 * it ends on. Screen readers hear every month and can step through them.
 */
export function SpendPlates({ months, average, picked, onScrub, onPick }: SpendPlatesProps) {
  const [{ width }, onLayout] = useLayoutSize();
  const plate = useImage(PLATE);
  const emerald = useImage(PICKED);
  const [scrubbed, setScrubbed] = useState<number | null>(null);
  // The same, for touches that arrive before the next render.
  const under = useRef<number | null>(null);
  const lit = scrubbed ?? picked;
  const { worth, counts } = useMemo(
    () =>
      plateStacks(
        months.map(({ total }) => total),
        size.most,
      ),
    [months],
  );

  const slide = useCallback(
    (index: number | null) => {
      if (index === under.current) return;
      under.current = index;
      if (index !== null) tick();
      setScrubbed(index);
      onScrub(index);
    },
    [onScrub],
  );
  const slideTo = useCallback(
    (x: number) => slide(shareAt(x, months.length, { ...size, width })),
    [slide, months.length, width],
  );
  const letGo = useCallback(() => {
    const index = under.current;
    slide(null);
    if (index !== null) onPick(index);
  }, [slide, onPick]);
  const handlers = useHorizontalPan({ onMove: slideTo, onEnd: letGo });

  const tap = ({ nativeEvent }: GestureResponderEvent) => {
    tick();
    onPick(shareAt(nativeEvent.locationX, months.length, { ...size, width }));
  };
  const last = months.length - 1;
  const step = ({ nativeEvent }: AccessibilityActionEvent) => {
    const by = nativeEvent.actionName === 'increment' ? 1 : -1;
    onPick(Math.max(0, Math.min(last, (picked ?? last) + by)));
  };

  const month = lit === null ? undefined : months[lit];
  return (
    <View {...handlers}>
      <Pressable
        testID="spend-plates"
        onPress={tap}
        accessibilityRole="adjustable"
        accessibilityLabel={describeSpendChart(months, average)}
        accessibilityValue={{
          text: month
            ? `${formatMonthShort(month.month)}, ${formatMoney(month.total)}`
            : 'All months',
        }}
        accessibilityActions={[{ name: 'increment' }, { name: 'decrement' }]}
        onAccessibilityAction={step}
        onLayout={onLayout}
      >
        {/* A finger's position is always the one in this view: nothing in it takes a touch. */}
        <View style={styles.stage}>
          {width > 0 && (
            <View style={StyleSheet.absoluteFill} pointerEvents="none">
              <DensityCanvas style={StyleSheet.absoluteFill}>
                {plate &&
                  emerald &&
                  counts.map((count, index) => (
                    <Stack
                      // Another number of plates is another stack: it falls into place anew.
                      key={`${months[index]?.month} ${count}`}
                      images={[plate, emerald]}
                      count={count}
                      x={shareX(index, counts.length, { ...size, width })}
                      index={index}
                      lit={lit === null || lit === index}
                    />
                  ))}
              </DensityCanvas>
              <Text
                variant="small"
                tone="muted"
                weight="medium"
                tabular
                maxFontSizeMultiplier={tokens.font.maxScale.tile}
                style={styles.worth}
              >
                One plate is {formatRupees(worth)}
              </Text>
              <View style={[StyleSheet.absoluteFill, styles.labels]}>
                {months.map(({ month: key, total }, index) => (
                  <Text
                    key={key}
                    variant="caption"
                    weight="semibold"
                    tone={lit === index ? 'bone' : 'muted'}
                    tabular
                    numberOfLines={1}
                    maxFontSizeMultiplier={tokens.font.maxScale.cell}
                    style={[styles.label, { bottom: overStack(counts[index] ?? 0) }]}
                  >
                    {total === 0 ? '–' : formatMoneyShort(total)}
                  </Text>
                ))}
              </View>
              <View style={[styles.labels, styles.names]}>
                {months.map(({ month: key }, index) => (
                  <Text
                    key={key}
                    variant="small"
                    weight={lit === index ? 'bold' : 'medium'}
                    tone={lit === index ? 'bone' : 'muted'}
                    numberOfLines={1}
                    maxFontSizeMultiplier={tokens.font.maxScale.tile}
                    style={styles.label}
                  >
                    {formatMonthShort(key)}
                  </Text>
                ))}
              </View>
            </View>
          )}
        </View>
      </Pressable>
    </View>
  );
}

/** Just over a stack, from the bottom of the stage (dp). */
function overStack(count: number): number {
  const stack = count === 0 ? 0 : size.width * PLATE_SHAPE + (count - 1) * size.step;
  return size.height - size.bottom + stack + tokens.space.xxs;
}

/** A plate's height as a share of its width, in both pictures. */
const PLATE_SHAPE = 68 / 192;

type StackProps = {
  /** A plate at rest, and an emerald one. */
  images: [SkImage, SkImage];
  count: number;
  /** The middle of the stack. */
  x: number;
  /** Which month it is: each begins a little after the one before. */
  index: number;
  lit: boolean;
};

/** One month's plates. They fall into place one by one, and spring apart a little when picked. */
function Stack({ images: [plate, emerald], count, x, index, lit }: StackProps) {
  const { reduced } = useMotionPolicy();
  const drawn = useEntrance('draw');
  const light = useSharedValue(lit ? 1 : 0);
  useEffect(() => {
    light.value = reduced ? Number(lit) : withTiming(Number(lit), timing('base'));
  }, [lit, reduced, light]);

  const scale = size.width / plate.width();
  const ground = size.bottom - plate.height() * scale;
  const sprites = useMemo(
    () => new Array(count).fill(rect(0, 0, plate.width(), plate.height())),
    [count, plate],
  );
  const transforms = useRSXformBuffer(count, (place, nth) => {
    'worklet';
    const start = index * motion.apart + (nth / size.most) * (1 - motion.each - 5 * motion.apart);
    const fallen = Math.max(0, Math.min(1, (drawn.value - start) / motion.each));
    const high = motion.fall * (1 - fallen) * (1 - fallen);
    const apart = reduced ? 0 : motion.spring * 4 * light.value * (1 - light.value);
    // One that has not begun to fall is not there yet.
    place.set(
      fallen === 0 ? 0 : scale,
      0,
      x - size.width / 2,
      ground - nth * (size.step + apart) - high,
    );
  });
  if (count === 0) return null;
  return (
    <>
      <Atlas image={plate} sprites={sprites} transforms={transforms} sampling={SMOOTH} />
      <Atlas
        image={emerald}
        sprites={sprites}
        transforms={transforms}
        sampling={SMOOTH}
        opacity={light}
      />
    </>
  );
}

const styles = StyleSheet.create({
  stage: { height: size.height },
  worth: { position: 'absolute', left: tokens.space.screen, top: tokens.space.xs },
  labels: { left: size.padX, right: size.padX, flexDirection: 'row', alignItems: 'flex-end' },
  label: { flex: 1, textAlign: 'center' },
  names: { position: 'absolute', bottom: 0 },
});
