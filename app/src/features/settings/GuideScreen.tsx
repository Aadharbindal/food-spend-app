import { router } from 'expo-router';
import { ArrowLeft } from 'lucide-react-native';
import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { leave } from '@/lib/leave';
import { Button } from '@/ui/primitives/Button';
import { IconButton } from '@/ui/primitives/IconButton';
import { ROW_RIPPLE } from '@/ui/primitives/ripple';
import { Text } from '@/ui/primitives/Text';
import { StageScreen } from '@/ui/StageScreen';
import { alpha, tokens } from '@/ui/tokens';
import { InvoicePaper } from '@/ui/visuals/InvoicePaper';

/** Only “Invoice” is a name from Zomato's app (seen on 26 December 2026): such names change. */
const STEPS = [
  'Open your past orders in the Zomato app',
  'Open an order and tap “Invoice”, next to the download icon',
  'Share the PDF to Thaali, or choose it here',
];

/** How to get invoices: by hand, from the user's own Zomato app. A step plays when it is tapped. */
export function GuideScreen() {
  const insets = useSafeAreaInsets();
  const [step, setStep] = useState<number>();
  return (
    <View style={styles.screen}>
      <StageScreen
        stage={<InvoicePaper scene="guide" step={step} />}
        stageLeast={tokens.size.paper.guide.least}
        footer={
          <Button
            kind="primary"
            label="Choose invoices"
            onPress={() => router.navigate('/upload')}
          />
        }
      >
        <Text variant="h1" weight="bold" accessibilityRole="header">
          Get your Zomato invoices
        </Text>
        <View style={styles.steps}>
          {STEPS.map((words, index) => (
            <Pressable
              key={words}
              onPress={() => setStep(index)}
              accessibilityRole="button"
              accessibilityLabel={`Step ${index + 1}. ${words}`}
              accessibilityState={{ selected: step === index }}
              android_ripple={ROW_RIPPLE}
              style={styles.step}
            >
              <View style={[styles.number, step === index && styles.playing]}>
                <Text
                  variant="small"
                  weight="bold"
                  tabular
                  tone={step === index ? 'onEmerald' : 'bone'}
                >
                  {index + 1}
                </Text>
              </View>
              <Text style={styles.words}>{words}</Text>
            </Pressable>
          ))}
        </View>
        <Text variant="small" tone="muted">
          Food delivery invoices only, for now.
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
  back: { position: 'absolute', left: tokens.space.md },
  steps: { marginVertical: tokens.space.xs },
  step: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.md,
    minHeight: tokens.size.touchTarget,
    paddingVertical: tokens.space.xs,
  },
  /** Grows with large text. */
  number: {
    minWidth: tokens.space.xxl,
    minHeight: tokens.space.xxl,
    borderRadius: tokens.radius.pill,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: alpha(tokens.color.white, 0.1),
  },
  playing: { backgroundColor: tokens.color.emerald },
  words: { flex: 1 },
});
