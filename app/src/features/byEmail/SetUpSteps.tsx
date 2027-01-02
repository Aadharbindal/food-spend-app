import { useState, type ReactNode } from 'react';
import { Linking, Share, StyleSheet, View } from 'react-native';

import { Button } from '@/ui/primitives/Button';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { Pill } from '@/ui/primitives/Pill';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { StepNumber } from '@/ui/primitives/StepNumber';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

import { GMAIL_SEARCH, messageToComputer, STEPS } from './setUpText';

/** What is left to do in Gmail, until the first order came. */
export function SetUpSteps({
  address,
  confirmUrl,
}: {
  address: string;
  confirmUrl: string | null;
}) {
  const [failed, setFailed] = useState(false);
  const attempt = (action: Promise<unknown>) => {
    setFailed(false);
    action.catch(() => setFailed(true));
  };
  return (
    <View style={styles.steps}>
      <View style={styles.send}>
        <Pill
          label="Send these steps to my computer"
          onPress={() => attempt(Share.share({ message: messageToComputer(address) }))}
        />
      </View>
      {failed && <ProblemText>That didn’t open on this phone. Try again.</ProblemText>}
      <Step number={1} {...STEPS.add}>
        <ToCopy>{address}</ToCopy>
      </Step>
      <Step number={2} {...STEPS.confirm} current={confirmUrl !== null}>
        {confirmUrl === null ? (
          <Text variant="small" tone="muted" accessibilityLiveRegion="polite">
            Waiting for Gmail. This can take a few minutes.
          </Text>
        ) : (
          <Button
            kind="primary"
            label="Confirm in Gmail"
            onPress={() => attempt(Linking.openURL(confirmUrl))}
          />
        )}
      </Step>
      <Step number={3} {...STEPS.filter}>
        <ToCopy>{GMAIL_SEARCH}</ToCopy>
      </Step>
    </View>
  );
}

type StepProps = {
  number: number;
  title: string;
  body: string;
  current?: boolean;
  children: ReactNode;
};

function Step({ number, title, body, current = false, children }: StepProps) {
  return (
    <View style={styles.step}>
      <StepNumber number={number} current={current} />
      <View style={styles.words}>
        <Text weight="semibold">{title}</Text>
        <Text tone="reading">{body}</Text>
        {children}
      </View>
    </View>
  );
}

/** Held down, it can be copied. */
function ToCopy({ children }: { children: string }) {
  return (
    <GlassCard style={styles.toCopy}>
      <Text selectable weight="medium">
        {children}
      </Text>
    </GlassCard>
  );
}

const styles = StyleSheet.create({
  steps: { gap: tokens.space.xl },
  send: { flexDirection: 'row' },
  /** From the top, or the number's disc grows as tall as the words. */
  step: { flexDirection: 'row', alignItems: 'flex-start', gap: tokens.space.md },
  words: { flex: 1, gap: tokens.space.sm },
  toCopy: { padding: tokens.space.md },
});
