/**
 * Every design-system component with sample data, for checking on a phone (development builds
 * only: loaded by src/app/__gallery.tsx behind `__DEV__`). Sample figures are the ones in the
 * approved samples.
 */
import { AlertTriangle, Check, WifiOff } from 'lucide-react-native';
import { useState, type ReactNode } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { dishImage } from '@/lib/dishes';

import { useMotionPolicy } from '../motion/useMotionPolicy';
import { Banner } from '../primitives/Banner';
import { Button } from '../primitives/Button';
import { Chip } from '../primitives/Chip';
import { GlassCard } from '../primitives/GlassCard';
import { Icon } from '../primitives/Icon';
import { Money } from '../primitives/Money';
import { Sheet } from '../primitives/Sheet';
import { Skeleton } from '../primitives/Skeleton';
import { Text } from '../primitives/Text';
import { tokens } from '../tokens';
import { DishRail } from '../visuals/DishRail';
import { Heatmap } from '../visuals/Heatmap';
import { InvoicePaper } from '../visuals/InvoicePaper';
import { Kadhai3D } from '../visuals/Kadhai3D';
import { MoneyBar } from '../visuals/MoneyBar';
import { SpendChart } from '../visuals/SpendChart';
import { SuccessTile } from '../visuals/SuccessTile';

const MONTHS = [
  { month: '2026-07', total: 520000 },
  { month: '2026-08', total: 480000 },
  { month: '2026-09', total: 610000 },
  { month: '2026-10', total: 560000 },
  { month: '2026-11', total: 608800 },
  { month: '2026-12', total: 718400 },
];
const DECEMBER_RUPEES = [
  248, 356, 420, 0, 690, 312, 326, 268, 184, 214, 530, 298, 0, 590, 640, 450, 0, 486, 0, 960, 0,
  212, 0, 0, 0, 0, 0, 0, 0, 0, 0,
];
const HEAT = DECEMBER_RUPEES.map((rupees, index) => ({ day: index + 1, total: rupees * 100 }));

/** `wide`: the content runs edge to edge, as the full-width visuals do on their screens. */
function Section({
  title,
  wide = false,
  children,
}: {
  title: string;
  wide?: boolean;
  children: ReactNode;
}) {
  return (
    <View style={styles.section}>
      <Text variant="overline" tone="muted">
        {title}
      </Text>
      {wide ? <View style={styles.wide}>{children}</View> : children}
    </View>
  );
}

export function Gallery() {
  const insets = useSafeAreaInsets();
  const policy = useMotionPolicy();
  const [sheetOpen, setSheetOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [plays, setPlays] = useState(0);
  return (
    <View style={styles.screen}>
      <ScrollView
        contentContainerStyle={[styles.content, { paddingTop: insets.top + tokens.space.md }]}
      >
        <Text variant="h1">Design system</Text>
        <Text variant="small" tone="muted">
          Reduce motion {policy.reduced ? 'on' : 'off'} · low RAM {policy.lowRam ? 'yes' : 'no'} ·
          gyroscope {policy.gyro ? 'on' : 'off'}
        </Text>

        <Section title="Welcome: kadhai" wide>
          <Kadhai3D />
        </Section>

        <Section title="Money and text">
          <Money paise={718400} size="hero" />
          <View style={styles.row}>
            <Money paise={48650} size="lg" />
            <Money paise={5360} size="md" tone="fee" />
            <Money paise={-4000} size="sm" tone="saving" />
          </View>
          <View style={styles.row}>
            <Chip label="+18% vs Nov" tone="fee" tabular />
            <Chip label="₹864 in fees" tabular />
            <Chip label="Saved" tone="saving" icon={Check} />
            <Chip label="Check" tone="fee" icon={AlertTriangle} />
          </View>
        </Section>

        <Section title="Spend chart">
          <SpendChart months={MONTHS} average={583133} />
        </Section>

        <Section title="Top dishes" wide>
          <DishRail
            dishes={[
              { name: 'Biryani', totalPaise: 194000, category: 'biryani' },
              { name: 'Paneer', totalPaise: 112000, category: 'paneer_curry' },
              { name: 'Cold Coffee', totalPaise: 68000, category: 'coffee_cold' },
              { name: 'Kitchen 42 Special', totalPaise: 31200, category: null },
            ]}
          />
        </Section>

        <Section title="Order days">
          <Heatmap heat={HEAT} heavyAbove={60000} month="2026-12" today={23} />
        </Section>

        <Section title="Money bar">
          <MoneyBar food={43700} fees={5360} tax={3540} discount={4000} />
        </Section>

        <Section title="Upload done" wide>
          <SuccessTile
            playKey={plays}
            images={[dishImage('paneer_curry'), dishImage('naan'), dishImage('samosa')]}
          />
        </Section>
        <Button label="Play again" kind="secondary" onPress={() => setPlays(plays + 1)} />

        <Section title="Invoice: your data" wide>
          <InvoicePaper scene="redact" />
        </Section>
        <Section title="Invoice: sign in" wide>
          <InvoicePaper scene="stack" />
        </Section>
        <Section title="Invoice: how to get it" wide>
          <InvoicePaper scene="guide" />
        </Section>
        <Section title="Invoice: upload" wide>
          <InvoicePaper scene="drop" />
        </Section>

        <Section title="Surfaces and states">
          <Banner message="You're offline. Showing what was saved." icon={WifiOff} />
          <Banner
            message="The numbers on this invoice don't add up."
            tone="fee"
            icon={AlertTriangle}
          />
          <GlassCard style={styles.card}>
            <Icon icon={Check} color="emerald" label="Encrypted" />
            <Text variant="small" tone="muted">
              PDFs are encrypted and deleted after 30 days.
            </Text>
          </GlassCard>
          <GlassCard tone="saving" tilt style={styles.card}>
            <Text variant="h3">Kept for your report</Text>
          </GlassCard>
          <View style={styles.skeletons}>
            <Skeleton width="60%" height={18} />
            <Skeleton width={160} height={40} radius="md" />
            <Skeleton width="100%" height={tokens.size.moneyBar} />
          </View>
        </Section>

        <Section title="Buttons and sheet">
          <Button label="Open the sheet" kind="primary" onPress={() => setSheetOpen(true)} />
          <Button
            label={loading ? 'Uploading' : 'Show loading'}
            kind="secondary"
            loading={loading}
            onPress={() => setLoading(true)}
          />
          <Button label="Delete account" kind="danger" onPress={() => setLoading(false)} />
        </Section>
      </ScrollView>
      <Sheet open={sheetOpen} onClose={() => setSheetOpen(false)}>
        <Text variant="h2">Something&apos;s wrong?</Text>
        <Text variant="body" tone="muted" style={styles.sheetBody}>
          Tell us what looks off and we will check the invoice.
        </Text>
        <Button label="Close" kind="secondary" onPress={() => setSheetOpen(false)} />
      </Sheet>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: tokens.color.ink },
  content: {
    paddingHorizontal: tokens.space.lg,
    paddingBottom: tokens.space.xxxl,
    gap: tokens.space.xs,
  },
  section: { gap: tokens.space.sm, marginTop: tokens.space.xl },
  wide: { marginHorizontal: -tokens.space.lg },
  row: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: tokens.space.sm },
  card: { padding: tokens.space.md, gap: tokens.space.xs, flexDirection: 'row' },
  skeletons: { gap: tokens.space.sm },
  sheetBody: { marginVertical: tokens.space.md },
});
