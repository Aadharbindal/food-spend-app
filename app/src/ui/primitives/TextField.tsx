import { StyleSheet, TextInput, View, type TextInputProps } from 'react-native';

import { tokens } from '../tokens';
import { ProblemText } from './ProblemText';
import { Text } from './Text';

export type TextFieldProps = Omit<TextInputProps, 'style'> & {
  label: string;
  /** What is wrong with what was typed. */
  error?: string | undefined;
};

/** A one-line text field with its label above it and its error right under it (spec 5.3). */
export function TextField({ label, error, ...input }: TextFieldProps) {
  return (
    <View style={styles.group}>
      {/* The field carries the same name, so a screen reader need not stop here first. */}
      <Text variant="small" weight="medium" importantForAccessibility="no">
        {label}
      </Text>
      <TextInput
        accessibilityLabel={label}
        accessibilityHint={error}
        placeholderTextColor={tokens.color.muted}
        selectionColor={tokens.color.emerald}
        {...input}
        style={styles.field}
      />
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
});
