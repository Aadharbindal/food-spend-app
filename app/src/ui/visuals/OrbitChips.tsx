import { StyleSheet, View } from 'react-native';
import Animated, { useAnimatedStyle, type SharedValue } from 'react-native-reanimated';

import { useLoop } from '../motion/presets';
import { Text } from '../primitives/Text';
import { tokens } from '../tokens';
import { TONES, type Tone } from '../tones';
import { orbitPoint } from './geometry';

export type OrbitChip = {
  /** The figure, e.g. "₹18,420" or "62 orders". */
  label: string;
  /** A second, smaller line, e.g. "in 6 months". */
  caption?: string;
  tone?: Tone;
};

export type OrbitChipsProps = { chips: OrbitChip[] };

const { orbit } = tokens.size;
/** The orbit's resting turn (radians): under Reduce motion the chips stand here. */
const STILL_TURN = 0;
/**
 * Where the orbit's centre sits, as a share of the stage height: above the middle, round the
 * dish rather than the plate (v3 `.orbit` at 45%).
 */
const CENTRE = 0.45;

function Chip({
  chip,
  index,
  count,
  turn,
}: {
  chip: OrbitChip;
  index: number;
  count: number;
  turn: SharedValue<number>;
}) {
  const place = useAnimatedStyle(() => {
    const point = orbitPoint(turn.value * 2 * Math.PI, index, count, orbit.x, orbit.y);
    return { transform: [{ translateX: point.x }, { translateY: point.y }] };
  });
  const colours = TONES[chip.tone ?? 'neutral'];
  return (
    <Animated.View testID={`orbit-chip-${index}`} style={[styles.anchor, place]}>
      <View style={[styles.tag, { backgroundColor: colours.fill, borderColor: colours.border }]}>
        <Text variant="small" weight="bold" tone={colours.text} tabular>
          {chip.label}
        </Text>
        {chip.caption !== undefined && (
          <Text variant="caption" tone="muted">
            {chip.caption}
          </Text>
        )}
      </View>
    </Animated.View>
  );
}

/**
 * Figures orbiting the Welcome plate (approved mockup): each chip runs round an ellipse and stays
 * upright. Lay it over a `Plate3D` of the same height. Screen readers hear every chip, in order.
 */
export function OrbitChips({ chips }: OrbitChipsProps) {
  const turn = useLoop('orbit', { still: STILL_TURN });
  const description = chips
    .map(({ label, caption }) => (caption === undefined ? label : `${label} ${caption}`))
    .join(', ');
  return (
    <View
      testID="orbit-chips"
      accessible
      accessibilityLabel={description}
      pointerEvents="none"
      style={styles.stage}
    >
      <View style={styles.centre}>
        {chips.map((chip, index) => (
          <Chip key={chip.label} chip={chip} index={index} count={chips.length} turn={turn} />
        ))}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  stage: { position: 'absolute', top: 0, right: 0, bottom: 0, left: 0 },
  centre: {
    position: 'absolute',
    left: '50%',
    top: `${CENTRE * 100}%`,
    width: 0,
    height: 0,
  },
  /**
   * A box centred on the chip's point on the orbit, wide enough for any chip, so the chip
   * centres on the point without wrapping.
   */
  anchor: {
    position: 'absolute',
    left: -orbit.x,
    top: -orbit.x / 2,
    width: orbit.x * 2,
    height: orbit.x,
    alignItems: 'center',
    justifyContent: 'center',
  },
  tag: {
    alignItems: 'center',
    paddingHorizontal: tokens.space.sm,
    paddingVertical: tokens.space.xs,
    borderRadius: tokens.radius.md,
    borderWidth: tokens.size.hairline,
  },
});
