import { ArrowLeft } from 'lucide-react-native';
import { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useOpenUpload } from '@/features/upload/useOpenUpload';
import { leave } from '@/lib/leave';
import { Button } from '@/ui/primitives/Button';
import { IconButton } from '@/ui/primitives/IconButton';
import { Pill } from '@/ui/primitives/Pill';
import { PressableRow } from '@/ui/primitives/PressableRow';
import { StepNumber } from '@/ui/primitives/StepNumber';
import { Text } from '@/ui/primitives/Text';
import { StageScreen } from '@/ui/StageScreen';
import { tokens } from '@/ui/tokens';
import { InvoicePaper } from '@/ui/visuals/InvoicePaper';

const SHARE = 'Share the PDF to Spendish, or choose it here';

/**
 * For each app, the PDF that has what was really paid. “Bill Summary” and “Invoice” are names from
 * Zomato's app (seen on 2 January 2027): such names change.
 */
const GUIDES = [
  {
    app: 'Zomato',
    steps: [
      'Open your past orders in the Zomato app',
      'Open an order and tap the download icon next to “Bill Summary”',
      SHARE,
    ],
    why: 'This PDF has everything you paid. The one from “Invoice” can leave out fees.',
  },
  {
    app: 'Swiggy and Toing',
    steps: [
      'Open the “order delivered” email of an order',
      'Print it and choose “Save as PDF”',
      SHARE,
    ],
    why: 'The email has what you paid, with coupons. The bills in the app leave coupons out.',
  },
] as const;
type Guide = (typeof GUIDES)[number];

/** How to get invoices by hand, app by app. A step plays when it is tapped. */
export function GuideScreen() {
  const insets = useSafeAreaInsets();
  const openUpload = useOpenUpload();
  const [guide, setGuide] = useState<Guide>(GUIDES[0]);
  const [step, setStep] = useState<number>();
  const choose = (next: Guide) => {
    setGuide(next);
    setStep(undefined);
  };
  return (
    <View style={styles.screen}>
      <StageScreen
        stage={<InvoicePaper scene="guide" step={step} />}
        stageLeast={tokens.size.paper.guide.least}
        footer={<Button kind="primary" label="Choose invoices" onPress={openUpload} />}
      >
        <Text variant="h1" weight="bold" accessibilityRole="header">
          Get your invoices
        </Text>
        <View style={styles.apps}>
          {GUIDES.map((each) => (
            <Pill
              key={each.app}
              label={each.app}
              selected={each === guide}
              onPress={() => choose(each)}
            />
          ))}
        </View>
        <View style={styles.steps}>
          {guide.steps.map((words, index) => (
            <PressableRow
              key={words}
              onPress={() => setStep(index)}
              accessibilityRole="button"
              accessibilityLabel={`Step ${index + 1}. ${words}`}
              accessibilityState={{ selected: step === index }}
              style={styles.step}
            >
              <StepNumber number={index + 1} current={step === index} />
              <Text style={styles.words}>{words}</Text>
            </PressableRow>
          ))}
        </View>
        <Text variant="small" tone="muted">
          {guide.why}
        </Text>
      </StageScreen>
      <View style={[styles.back, { top: insets.top + tokens.space.xs }]}>
        <IconButton icon={ArrowLeft} label="Back" onPress={leave} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: tokens.color.ink },
  back: { position: 'absolute', left: tokens.space.corner },
  apps: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: tokens.space.xs,
    marginTop: tokens.space.xs,
  },
  steps: { marginVertical: tokens.space.xs },
  step: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.md,
    minHeight: tokens.size.touchTarget,
    paddingVertical: tokens.space.xs,
  },
  words: { flex: 1 },
});
