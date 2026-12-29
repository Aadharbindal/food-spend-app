import { TextField, type TextFieldProps } from '@/ui/primitives/TextField';

import { EMAIL_PROBLEM } from './problemCopy';
import type { EmailStepState } from './useEmailStep';

export type EmailFieldProps = {
  step: EmailStepState;
  /** What the keyboard's own key does. */
  returnKeyType: NonNullable<TextFieldProps['returnKeyType']>;
  onSubmitEditing?: () => void;
};

/** The address of the account. */
export function EmailField({ step, returnKeyType, onSubmitEditing }: EmailFieldProps) {
  const { failure } = step;
  return (
    <TextField
      label="Email"
      valid={step.valid}
      error={failure?.from === 'email' ? EMAIL_PROBLEM[failure.problem] : undefined}
      value={step.email}
      onChangeText={step.change}
      onSubmitEditing={onSubmitEditing}
      submitBehavior={onSubmitEditing ? 'submit' : 'blurAndSubmit'}
      placeholder="you@example.com"
      inputMode="email"
      autoComplete="email"
      autoCapitalize="none"
      autoCorrect={false}
      returnKeyType={returnKeyType}
    />
  );
}
