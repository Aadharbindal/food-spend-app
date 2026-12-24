import { Pressable, StyleSheet, View } from 'react-native';

import { useMotionPolicy } from '../motion/useMotionPolicy';
import { alpha, tokens } from '../tokens';
import { GradientFill } from './GradientFill';
import { Sweep } from './Skeleton';
import { Text, type TextTone } from './Text';

export type ButtonKind = 'primary' | 'secondary' | 'danger';

export type ButtonProps = {
  label: string;
  onPress: () => void;
  /** `primary`: the screen's one main action. `danger`: deletes or cannot be undone. */
  kind: ButtonKind;
  /** While true the button shows a sweep, ignores presses and tells screen readers it is busy. */
  loading?: boolean;
};

const { color } = tokens;

type Look = {
  gradient: [string, string] | null;
  text: TextTone;
  /** Soft coloured glow under the button (off under 3 GiB of RAM). */
  glow: string | null;
};

const LOOK: Record<ButtonKind, Look> = {
  primary: {
    gradient: [color.emeraldLight, color.emeraldDeep],
    text: 'onEmerald',
    glow: `0 10px 28px ${alpha(color.emerald, 0.28)}`,
  },
  secondary: { gradient: null, text: 'bone', glow: null },
  danger: {
    gradient: [color.redLight, color.red],
    text: 'ink',
    glow: `0 10px 28px ${alpha(color.red, 0.28)}`,
  },
};

/** Scale while pressed: a small push, skipped under Reduce motion. */
const PRESSED_SCALE = 0.98;

/** A full-width action button (v3 `.btn`, `.btn-2`, `.btn-red`). */
export function Button({ label, onPress, kind, loading = false }: ButtonProps) {
  const { reduced, lowRam } = useMotionPolicy();
  const look = LOOK[kind];
  return (
    <Pressable
      onPress={onPress}
      disabled={loading}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: loading, busy: loading }}
      style={({ pressed }) => [
        styles.button,
        look.gradient === null && styles.outline,
        look.glow !== null && !lowRam && { boxShadow: look.glow },
        pressed && !reduced && { transform: [{ scale: PRESSED_SCALE }] },
      ]}
    >
      {look.gradient && <GradientFill colors={look.gradient} radius={tokens.radius.lg} />}
      <Text variant="h3" weight="bold" tone={look.text} style={loading && styles.waiting}>
        {label}
      </Text>
      {loading && (
        <View style={styles.track}>
          <Sweep color={tokens.color[look.text]} />
        </View>
      )}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    height: tokens.size.button,
    borderRadius: tokens.radius.lg,
    alignItems: 'center',
    justifyContent: 'center',
    flexDirection: 'row',
    gap: tokens.space.xs,
    paddingHorizontal: tokens.space.lg,
    overflow: 'hidden',
  },
  outline: {
    borderWidth: tokens.size.hairline,
    borderColor: alpha(color.white, 0.16),
    backgroundColor: alpha(color.white, 0.03),
  },
  waiting: { opacity: 0.7 },
  /** The loading sweep runs along the bottom edge, inside the button. */
  track: {
    position: 'absolute',
    left: tokens.space.xl,
    right: tokens.space.xl,
    bottom: tokens.space.xs,
    height: tokens.size.grabber.height,
    borderRadius: tokens.radius.xs,
    overflow: 'hidden',
  },
});
