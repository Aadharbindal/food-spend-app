import { StyleSheet, View } from 'react-native';

import { describeError } from '@/lib/errors';
import { Button } from '@/ui/primitives/Button';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Text } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';

import type { OrderWrite } from './mutations';

export type DeleteFormProps = {
  title: string;
  body: string;
  /** The red button. */
  label: string;
  write: Pick<OrderWrite<never>, 'busy' | 'error'>;
  onConfirm: () => void;
  onKeep: () => void;
};

/** Asks once more before something is gone for good. */
export function DeleteForm({ title, body, label, write, onConfirm, onKeep }: DeleteFormProps) {
  return (
    <View style={styles.form}>
      <SectionTitle>{title}</SectionTitle>
      <Text tone="reading">{body}</Text>
      {write.error && <ProblemText>{describeError(write.error)}</ProblemText>}
      <Button kind="danger" label={label} loading={write.busy} onPress={onConfirm} />
      <Button kind="secondary" label="Keep it" disabled={write.busy} onPress={onKeep} />
    </View>
  );
}

const styles = StyleSheet.create({ form: { gap: tokens.space.md } });
