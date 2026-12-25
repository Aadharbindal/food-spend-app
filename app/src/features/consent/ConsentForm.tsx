import { router } from 'expo-router';
import { useState, type ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';

import { Button } from '@/ui/primitives/Button';
import { Checkbox } from '@/ui/primitives/Checkbox';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Text } from '@/ui/primitives/Text';
import { TextLink } from '@/ui/primitives/TextLink';
import { StageScreen } from '@/ui/StageScreen';
import { tokens } from '@/ui/tokens';
import { InvoicePaper } from '@/ui/visuals/InvoicePaper';

export type ConsentFormProps = {
  title: string;
  /** Why it is asked again; not needed the first time. */
  body?: string;
  onAgree: () => Promise<void>;
  /** The consent is being sent. */
  busy?: boolean;
  /** Under the button: a way out for a signed-in user. */
  wayOut?: ReactNode;
};

const FACTS = [
  { value: '30 days', label: 'then PDFs are deleted' },
  { value: 'Any time', label: 'export or delete it all' },
];

/** "Your data" (screen 2): what is kept, the full notice one tap away, two ticks and Agree. */
export function ConsentForm({ title, body, onAgree, busy = false, wayOut }: ConsentFormProps) {
  const [adult, setAdult] = useState(false);
  const [read, setRead] = useState(false);
  const [notSaved, setNotSaved] = useState(false);

  const agree = () => {
    setNotSaved(false);
    onAgree().catch(() => setNotSaved(true));
  };

  return (
    <StageScreen
      stage={<InvoicePaper scene="redact" />}
      stageLeast={tokens.size.paper.redact.least}
      footer={
        <>
          {notSaved && (
            <ProblemText>Your choice couldn’t be saved on this phone. Try again.</ProblemText>
          )}
          <Button
            kind="primary"
            label="Agree and continue"
            disabled={!adult || !read}
            loading={busy}
            onPress={agree}
          />
          {wayOut}
        </>
      }
    >
      <Text variant="h1" weight="bold" accessibilityRole="header">
        {title}
      </Text>
      {body !== undefined && (
        <Text tone="muted" style={styles.body}>
          {body}
        </Text>
      )}
      {/* What the black bars show, in words. The original PDF, which has it all, is the next fact. */}
      <Text tone="muted" style={styles.body}>
        We take dishes and prices from your invoices, not your name, address or phone.
      </Text>
      <View style={styles.facts}>
        {FACTS.map(({ value, label }) => (
          <View key={value} style={styles.fact} accessible>
            <Text variant="h2" weight="bold">
              {value}
            </Text>
            <Text variant="small" tone="muted">
              {label}
            </Text>
          </View>
        ))}
      </View>
      <TextLink
        role="link"
        align="start"
        label="Read the full privacy notice"
        onPress={() => router.navigate('/notice')}
      />
      <View style={styles.ticks}>
        <Checkbox label="I am 18 or older" checked={adult} onChange={setAdult} />
        <Checkbox label="I have read the notice and I agree" checked={read} onChange={setRead} />
      </View>
    </StageScreen>
  );
}

const styles = StyleSheet.create({
  body: { marginTop: tokens.space.xs },
  facts: {
    flexDirection: 'row',
    gap: tokens.space.xl,
    marginTop: tokens.space.sm,
    marginBottom: tokens.space.xs,
  },
  fact: { flex: 1 },
  ticks: { gap: tokens.space.xs, marginTop: tokens.space.xs },
});
