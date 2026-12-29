import { Check, Circle } from 'lucide-react-native';
import { StyleSheet, View } from 'react-native';

import { Icon } from '@/ui/primitives/Icon';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Text } from '@/ui/primitives/Text';
import type { TextFieldProps } from '@/ui/primitives/TextField';
import { tokens } from '@/ui/tokens';

import { PASSWORD_MIN } from './password';
import { PasswordField } from './PasswordField';
import type { PasswordStepState } from './usePasswordStep';

/** The field for a password to be chosen, and what it still has to be. */
export function NewPassword({
  label,
  step,
  inputRef,
}: { label: string; step: PasswordStepState } & Pick<TextFieldProps, 'inputRef'>) {
  return (
    <View style={styles.group}>
      <PasswordField
        isNew
        inputRef={inputRef}
        label={label}
        value={step.password}
        onChangeText={step.change}
        onSubmitEditing={step.save}
        returnKeyType="done"
      />
      <View>
        <Rule met={step.rules.long}>{`${PASSWORD_MIN} or more characters`}</Rule>
        <Rule met={step.rules.hardToGuess}>Not one that is easy to guess</Rule>
      </View>
      {step.problem !== null && <ProblemText>{step.problem}</ProblemText>}
    </View>
  );
}

function Rule({ met, children }: { met: boolean; children: string }) {
  return (
    <View
      style={styles.rule}
      accessible
      accessibilityLabel={`${children}, ${met ? 'done' : 'not yet'}`}
    >
      <Icon icon={met ? Check : Circle} size="small" color={met ? 'emerald' : 'muted'} />
      <Text variant="small" tone={met ? 'bone' : 'muted'} style={styles.words}>
        {children}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  group: { gap: tokens.space.sm },
  rule: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.xs,
    paddingVertical: tokens.space.xxs,
  },
  words: { flex: 1 },
});
