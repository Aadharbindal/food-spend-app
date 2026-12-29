import { useEffect } from 'react';
import { StyleSheet, View } from 'react-native';
import Animated, { useAnimatedStyle, useSharedValue, withSpring } from 'react-native-reanimated';

import { tick } from '../haptics';
import { spring } from '../motion/presets';
import { useMotionPolicy } from '../motion/useMotionPolicy';
import { alpha, shadow, tokens } from '../tokens';
import { GradientFill } from './GradientFill';
import { PressableRow } from './PressableRow';
import { Text } from './Text';

export type SwitchRowProps = {
  label: string;
  note: string;
  on: boolean;
  disabled?: boolean;
  onChange: (on: boolean) => void;
};

const { width, height, knob, gap } = tokens.size.switch;

/** A line of the settings that is on or off. */
export function SwitchRow({ label, note, on, disabled = false, onChange }: SwitchRowProps) {
  return (
    <PressableRow
      onPress={() => {
        tick();
        onChange(!on);
      }}
      disabled={disabled}
      accessibilityRole="switch"
      accessibilityLabel={`${label}, ${note}`}
      accessibilityState={{ checked: on, disabled }}
      style={styles.row}
    >
      <View style={styles.text}>
        <Text weight="medium" tone={disabled ? 'muted' : 'bone'}>
          {label}
        </Text>
        <Text variant="small" tone="muted">
          {note}
        </Text>
      </View>
      <Switch on={on} />
    </PressableRow>
  );
}

/** A steel knob in a groove that lights up emerald. */
function Switch({ on }: { on: boolean }) {
  const { reduced } = useMotionPolicy();
  const place = useSharedValue(on ? 1 : 0);
  useEffect(() => {
    const to = on ? 1 : 0;
    place.set(reduced ? to : withSpring(to, spring('gentle')));
  }, [on, reduced, place]);
  const lit = useAnimatedStyle(() => ({ opacity: place.value }));
  const moved = useAnimatedStyle(() => ({
    transform: [{ translateX: place.value * (width - knob - 2 * gap) }],
  }));
  return (
    <View style={styles.groove}>
      <Animated.View style={[StyleSheet.absoluteFill, lit]}>
        <GradientFill colors={[tokens.color.emeraldDeep, tokens.color.emerald]} />
      </Animated.View>
      <Animated.View style={[styles.knob, moved]}>
        <View style={styles.face} />
      </Animated.View>
    </View>
  );
}

const { black, white, bone, muted, porcelain } = tokens.color;
const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.md,
    minHeight: tokens.size.field,
    paddingVertical: tokens.space.sm,
    borderBottomWidth: tokens.size.hairline,
    borderColor: tokens.color.glassBorder,
  },
  text: { flex: 1 },
  groove: {
    width,
    height,
    padding: gap,
    borderRadius: height / 2,
    overflow: 'hidden',
    backgroundColor: tokens.color.skeletonHighlight,
    boxShadow: `inset 0 2px 4px ${alpha(black, 0.65)}, inset 0 0 0 1px ${alpha(white, 0.1)}`,
  },
  knob: {
    width: knob,
    height: knob,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: knob / 2,
    backgroundColor: porcelain,
    backgroundImage: `linear-gradient(135deg, ${white} 0%, ${muted} 46%, ${bone} 60%, ${muted} 100%)`,
    boxShadow: shadow('thumb', black),
  },
  /** Its middle, turned the other way, so that a rim shows. */
  face: {
    width: knob * 0.72,
    height: knob * 0.72,
    borderRadius: knob / 2,
    backgroundImage: `linear-gradient(135deg, ${muted} 0%, ${bone} 55%, ${white} 100%)`,
  },
});
