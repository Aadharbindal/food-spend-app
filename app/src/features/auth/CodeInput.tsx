import { useEffect } from 'react';
import { StyleSheet, TextInput, View } from 'react-native';
import Animated, {
  useAnimatedStyle,
  useSharedValue,
  withRepeat,
  withSequence,
  withTiming,
} from 'react-native-reanimated';

import { useCovered } from '@/ui/motion/curtain';
import { useMotionPolicy } from '@/ui/motion/useMotionPolicy';
import { Text } from '@/ui/primitives/Text';
import { alpha, tokens } from '@/ui/tokens';

import { Caret } from './Caret';

export const CODE_LENGTH = 6;

/** The code in whatever was typed or pasted: "Your code: 123 456" gives "123456". */
export function digitsOf(text: string): string {
  return text.replace(/\D/g, '').slice(0, CODE_LENGTH);
}

export type CodeInputProps = {
  value: string;
  onChange: (code: string) => void;
  /** A code that was refused: shown in red until the next digit starts a new one. */
  rejected: string | null;
};

const BOXES = Array.from({ length: CODE_LENGTH }, (_, index) => index);

/**
 * Six boxes over one text field, so typing, paste, autofill and screen readers work as in any
 * field. The field itself is as good as invisible; the boxes show its text.
 */
export function CodeInput({ value, onChange, rejected }: CodeInputProps) {
  const { reduced } = useMotionPolicy();
  const covered = useCovered();
  const offset = useSharedValue(0);
  useEffect(() => {
    if (rejected === null || reduced) return;
    const { by, beat } = tokens.motion.shake;
    offset.value = withSequence(
      withRepeat(
        withSequence(withTiming(-by, { duration: beat }), withTiming(by, { duration: beat })),
        2,
      ),
      withTiming(0, { duration: beat }),
    );
  }, [rejected, reduced, offset]);
  const shake = useAnimatedStyle(() => ({ transform: [{ translateX: offset.value }] }));

  const shown = rejected ?? value;
  const complete = rejected === null && value.length === CODE_LENGTH;
  /** The box the next digit goes in. */
  const next = rejected === null ? value.length : null;
  return (
    <Animated.View style={[styles.code, shake]}>
      <View
        style={styles.boxes}
        accessibilityElementsHidden
        importantForAccessibility="no-hide-descendants"
      >
        {BOXES.map((index) => (
          <View
            key={index}
            style={[
              styles.box,
              rejected === null && index < value.length && styles.filled,
              index === next && styles.next,
              complete && styles.complete,
              rejected !== null && styles.rejected,
            ]}
          >
            {index === next && <Caret />}
            <Text
              variant="h2"
              weight="bold"
              tabular
              tone={rejected !== null ? 'redOnTint' : complete ? 'emerald' : 'bone'}
              maxFontSizeMultiplier={tokens.font.maxScale.tile}
              style={tokens.size.codeBox.digit}
            >
              {shown[index] ?? ''}
            </Text>
          </View>
        ))}
      </View>
      <TextInput
        // A new field once the opening film is gone: the keyboard must not come up over the film.
        key={covered ? 'covered' : 'open'}
        accessibilityLabel={`${CODE_LENGTH}-digit code`}
        value={value}
        // No maxLength: it would cut a pasted "123 456" before the space is taken out.
        onChangeText={(text) => onChange(digitsOf(text))}
        autoFocus={!covered}
        inputMode="numeric"
        autoComplete="one-time-code"
        caretHidden
        selectionColor="transparent"
        style={styles.field}
      />
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  code: {
    height: tokens.size.codeBox.height,
    marginTop: tokens.space.lg,
    marginBottom: tokens.space.xs,
  },
  boxes: { flex: 1, flexDirection: 'row', gap: tokens.space.xs },
  box: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: tokens.radius.md,
    borderWidth: tokens.size.hairline,
    borderColor: tokens.color.dim,
    backgroundColor: tokens.color.sheetTo,
  },
  filled: { borderColor: tokens.color.muted },
  next: { borderColor: tokens.color.emerald },
  complete: {
    borderColor: tokens.color.emerald,
    transform: [{ translateY: -tokens.size.codeBox.rise }],
  },
  rejected: {
    borderColor: tokens.color.red,
    backgroundColor: alpha(tokens.color.red, 0.12),
  },
  // Android draws a transparent text colour as a faint shadow, and hides a view at opacity 0 from
  // screen readers: this is neither.
  field: { ...StyleSheet.absoluteFill, opacity: 0.01 },
});
