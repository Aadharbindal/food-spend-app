import { Check } from 'lucide-react-native';
import { useState } from 'react';
import { StyleSheet, TextInput, View, type TextInputProps } from 'react-native';

import { tokens } from '../tokens';
import { Icon } from './Icon';
import { ProblemText } from './ProblemText';
import { Text } from './Text';

export type TextFieldProps = Omit<TextInputProps, 'style'> & {
  label: string;
  /** The heading right above says what goes in here, so the label is only read out. */
  titled?: boolean;
  /** What was typed can be used: a tick at the end of the field. */
  valid?: boolean;
  /** What is wrong with what was typed. */
  error?: string | undefined;
};

/** A one-line text field with its label above it and its error right under it (spec 5.3). */
export function TextField({
  label,
  titled = false,
  valid = false,
  error,
  ...input
}: TextFieldProps) {
  const [focused, setFocused] = useState(false);
  return (
    <View style={styles.group}>
      {/* The field carries the same name, so a screen reader need not stop here first. */}
      {!titled && (
        <Text variant="small" weight="medium" importantForAccessibility="no">
          {label}
        </Text>
      )}
      <View>
        <TextInput
          accessibilityLabel={label}
          accessibilityHint={error}
          placeholderTextColor={tokens.color.muted}
          selectionColor={tokens.color.emerald}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          {...input}
          style={[styles.field, focused && styles.focused, valid && styles.withTick]}
        />
        {valid && (
          <View testID="field-valid" style={styles.tick} pointerEvents="none">
            <Icon icon={Check} size="small" color="onEmerald" />
          </View>
        )}
      </View>
      {error !== undefined && <ProblemText>{error}</ProblemText>}
    </View>
  );
}

const styles = StyleSheet.create({
  group: { gap: tokens.space.xs },
  field: {
    ...tokens.size.body,
    // A set line height clips the text of a single-line field on Android.
    lineHeight: undefined,
    minHeight: tokens.size.field,
    paddingHorizontal: tokens.space.md,
    borderRadius: tokens.radius.lg,
    borderWidth: tokens.size.hairline,
    borderColor: tokens.color.dim,
    backgroundColor: tokens.color.sheetTo,
    color: tokens.color.bone,
    fontFamily: tokens.font.family,
    fontWeight: tokens.font.weight.medium,
  },
  focused: { borderColor: tokens.color.emerald },
  withTick: { paddingRight: tokens.space.xxxl },
  tick: {
    position: 'absolute',
    right: tokens.space.sm,
    top: (tokens.size.field - tokens.size.icon.large) / 2,
    width: tokens.size.icon.large,
    height: tokens.size.icon.large,
    borderRadius: tokens.radius.pill,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: tokens.color.emerald,
  },
});
