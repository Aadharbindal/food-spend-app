import { Pressable, StyleSheet, View } from 'react-native';

import { useMotionPolicy } from '../motion/useMotionPolicy';
import { alpha, shadow, tokens } from '../tokens';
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
  /** Greyed out until it can be pressed, e.g. while a form is incomplete. */
  disabled?: boolean;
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
    glow: shadow('button', color.emerald),
  },
  secondary: { gradient: null, text: 'bone', glow: null },
  danger: {
    gradient: [color.redLight, color.red],
    text: 'ink',
    glow: shadow('button', color.red),
  },
};

const DISABLED: Look = { gradient: null, text: 'muted', glow: null };

/** Scale while pressed: a small push, skipped under Reduce motion. */
const PRESSED_SCALE = 0.98;

/** A full-width action button (v3 `.btn`, `.btn-2`, `.btn-red`). */
export function Button({ label, onPress, kind, loading = false, disabled = false }: ButtonProps) {
  const { reduced, lowRam } = useMotionPolicy();
  // A busy button keeps its own look: only one that cannot be pressed yet goes grey.
  const look = disabled && !loading ? DISABLED : LOOK[kind];
  const blocked = disabled || loading;
  return (
    <Pressable
      onPress={onPress}
      disabled={blocked}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: blocked, busy: loading }}
      style={({ pressed }) => [
        styles.button,
        look === LOOK.secondary && styles.outline,
        look === DISABLED && styles.disabled,
        // Under the gradient, which Android can leave undrawn after a font size change.
        look.gradient && { backgroundColor: look.gradient[1] },
        look.glow !== null && !lowRam && { boxShadow: look.glow },
        pressed && !reduced && { transform: [{ scale: PRESSED_SCALE }] },
      ]}
    >
      {look.gradient && <GradientFill colors={look.gradient} radius={tokens.radius.lg} />}
      <Text
        variant="h3"
        weight="bold"
        tone={look.text}
        style={[styles.label, loading && styles.waiting]}
      >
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
    // Grows when large text wraps.
    minHeight: tokens.size.button,
    paddingVertical: tokens.space.xs,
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
  disabled: { backgroundColor: color.disabled },
  label: { textAlign: 'center' },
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
