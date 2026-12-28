import { Check } from 'lucide-react-native';
import { useState, type ComponentRef, type Ref } from 'react';
import { Pressable, StyleSheet, TextInput, View, type TextInputProps } from 'react-native';

import { tokens } from '../tokens';
import { Icon } from './Icon';
import { dimmed } from './pressed';
import { ProblemText } from './ProblemText';
import { Text } from './Text';

export type TextFieldInput = ComponentRef<typeof TextInput>;

export type TextFieldProps = Omit<TextInputProps, 'style'> & {
  label: string;
  /** The heading right above says what goes in here, so the label is only read out. */
  titled?: boolean;
  /** What was typed can be used: a tick at the end of the field. */
  valid?: boolean;
  /** What is wrong with what was typed. */
  error?: string | undefined;
  /** For the field before it, whose "next" key leads here. */
  inputRef?: Ref<TextFieldInput> | undefined;
  /** A word at the end of the field that does something to it, e.g. "Show". */
  action?: { label: string; hint: string; onPress: () => void };
};

/** A one-line text field with its label above it and its error right under it (spec 5.3). */
export function TextField({
  label,
  titled = false,
  valid = false,
  error,
  action,
  inputRef,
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
          ref={inputRef}
          accessibilityLabel={label}
          accessibilityHint={error}
          placeholderTextColor={tokens.color.muted}
          selectionColor={tokens.color.emerald}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          {...input}
          style={[
            styles.field,
            focused && styles.focused,
            valid && styles.withTick,
            action && styles.withAction,
          ]}
        />
        {action && (
          <Pressable
            onPress={action.onPress}
            accessibilityRole="button"
            accessibilityLabel={action.hint}
            style={(state) => [styles.action, dimmed(state)]}
          >
            <Text variant="small" weight="semibold">
              {action.label}
            </Text>
          </Pressable>
        )}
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
  withAction: { paddingRight: tokens.space.xxxl + tokens.space.lg },
  action: {
    position: 'absolute',
    right: 0,
    top: 0,
    bottom: 0,
    minWidth: tokens.size.touchTarget,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: tokens.space.md,
  },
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
