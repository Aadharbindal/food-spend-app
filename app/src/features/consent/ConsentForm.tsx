import { router } from 'expo-router';
import { useState, type ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';

import { Button } from '@/ui/primitives/Button';
import { Checkbox } from '@/ui/primitives/Checkbox';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Text } from '@/ui/primitives/Text';
import { TextLink } from '@/ui/primitives/TextLink';
import { StageScreen } from '@/ui/StageScreen';
import { tokens } from '@/ui/tokens';
import { InvoicePaper } from '@/ui/visuals/InvoicePaper';

export type ConsentFormProps = {
  /** The way back and the steps, when signing up. */
  header?: ReactNode;
  title: string;
  /** Why it is asked again; not needed the first time. */
  body?: string;
  onAgree: () => Promise<void>;
  /** The consent is being sent. */
  busy?: boolean;
  /** Under the button: a way out for a signed-in user. */
  wayOut?: ReactNode;
};

/** What the black bars on the invoice show, in words. */
const KEPT = ['Dishes', 'Prices and fees', 'Restaurant, date'];
const LEFT_OUT = ['Your name', 'Your address', 'Your phone'];

/** "Your data" (screen 2): what is kept, the full notice one tap away, two ticks and Agree. */
export function ConsentForm({
  header,
  title,
  body,
  onAgree,
  busy = false,
  wayOut,
}: ConsentFormProps) {
  const [adult, setAdult] = useState(false);
  const [read, setRead] = useState(false);
  const [notSaved, setNotSaved] = useState(false);

  const agree = () => {
    setNotSaved(false);
    onAgree().catch(() => setNotSaved(true));
  };

  return (
    <StageScreen
      header={header}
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
      <GlassCard style={styles.facts}>
        <Facts title="We take" facts={KEPT} />
        <View style={styles.divider} />
        <Facts title="We leave out" facts={LEFT_OUT} struck />
      </GlassCard>
      {/* The PDF itself has it all, so what becomes of it is said right here. */}
      <Text variant="small" tone="muted" style={styles.body}>
        The PDF itself is deleted after 30 days. Export or delete everything any time.
      </Text>
      <TextLink
        role="link"
        align="start"
        label="Read the full privacy notice"
        onPress={() => router.navigate('/notice')}
      />
      <GlassCard style={styles.ticks}>
        <Checkbox label="I am 18 or older" checked={adult} onChange={setAdult} />
        <View style={styles.rule} />
        <Checkbox label="I have read the notice and I agree" checked={read} onChange={setRead} />
      </GlassCard>
    </StageScreen>
  );
}

type FactsProps = { title: string; facts: string[]; struck?: boolean };

/** One side of the comparison; a screen reader hears it as one sentence. */
function Facts({ title, facts, struck = false }: FactsProps) {
  return (
    <View style={styles.side} accessible accessibilityLabel={`${title}: ${facts.join(', ')}`}>
      <Text variant="small" tone="muted">
        {title}
      </Text>
      {facts.map((fact) => (
        <Text
          key={fact}
          weight="semibold"
          tone={struck ? 'muted' : 'bone'}
          style={struck && styles.struck}
        >
          {fact}
        </Text>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  body: { marginTop: tokens.space.xs },
  facts: { flexDirection: 'row', marginTop: tokens.space.sm, paddingVertical: tokens.space.sm },
  side: { flex: 1, paddingHorizontal: tokens.space.md, gap: tokens.space.xxs / 2 },
  struck: { textDecorationLine: 'line-through', textDecorationColor: tokens.color.red },
  divider: { width: tokens.size.hairline, backgroundColor: tokens.color.glassBorder },
  ticks: {
    marginTop: tokens.space.xs,
    paddingHorizontal: tokens.space.md,
    paddingVertical: tokens.space.xxs,
  },
  rule: { height: tokens.size.hairline, backgroundColor: tokens.color.glassBorder },
});
