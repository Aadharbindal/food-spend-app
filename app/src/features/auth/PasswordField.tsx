import { useState } from 'react';

import { TextField, type TextFieldProps } from '@/ui/primitives/TextField';

import { PASSWORD_MAX } from './password';

export type PasswordFieldProps = Pick<
  TextFieldProps,
  'label' | 'value' | 'onChangeText' | 'onSubmitEditing' | 'error' | 'returnKeyType' | 'inputRef'
> & {
  /** Tells the phone's password manager whether to fill one in or to offer a new one. */
  isNew?: boolean;
};

/** Hidden until the user asks to see it. */
export function PasswordField({ isNew = false, ...field }: PasswordFieldProps) {
  const [shown, setShown] = useState(false);
  return (
    <TextField
      {...field}
      secureTextEntry={!shown}
      maxLength={PASSWORD_MAX}
      autoComplete={isNew ? 'new-password' : 'current-password'}
      autoCapitalize="none"
      autoCorrect={false}
      action={{
        label: shown ? 'Hide' : 'Show',
        hint: `${shown ? 'Hide' : 'Show'} password`,
        onPress: () => setShown(!shown),
      }}
    />
  );
}
