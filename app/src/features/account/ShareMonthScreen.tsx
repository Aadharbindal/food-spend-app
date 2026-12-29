import { Image as Drawn, useFonts, useImage, type SkImage } from '@shopify/react-native-skia';
import { useCallback, useMemo, useState, type ReactNode } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { MonthPicker } from '@/features/orders/MonthPicker';
import { useDishItems, useOrders, type OrderListRow } from '@/features/orders/queries';
import { exportProblem } from '@/features/settings/settingsText';
import { dishCategory, dishImage } from '@/lib/dishes';
import { describeError } from '@/lib/errors';
import { useNow } from '@/lib/foreground';
import { leave } from '@/lib/leave';
import { shareFile } from '@/lib/sharedFile';
import type { ItemRow } from '@/lib/summary';
import { BackHeader } from '@/ui/BackHeader';
import { DensityCanvas } from '@/ui/DensityCanvas';
import { Button } from '@/ui/primitives/Button';
import { Pill } from '@/ui/primitives/Pill';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Skeleton } from '@/ui/primitives/Skeleton';
import { SwitchRow } from '@/ui/primitives/SwitchRow';
import { Text } from '@/ui/primitives/Text';
import { ScreenFooter } from '@/ui/ScreenFooter';
import { ScreenWithSheet } from '@/ui/ScreenWithSheet';
import { tokens } from '@/ui/tokens';
import { drawPoster, type PosterParts, type PosterWords } from '@/ui/visuals/posterDrawing';

import { monthFacts, orderedMonths, posterText } from './monthFacts';
import { useSharing } from './useSharing';

const PLATE = require('../../../assets/visuals/budget.webp');
const LOGO = require('../../../assets/visuals/logo.webp');
const FACES = {
  [tokens.font.family]: [
    require('../../../assets/fonts/Geist-Medium.ttf'),
    require('../../../assets/fonts/Geist-SemiBold.ttf'),
    require('../../../assets/fonts/Geist-Bold.ttf'),
    require('../../../assets/fonts/Geist-ExtraBold.ttf'),
  ],
};

/** Makes a picture of one month, to send to friends. What it shows is the file that they get. */
export function ShareMonthScreen() {
  const orders = useOrders();
  const items = useDishItems();
  const failed = orders.error ?? items.error;
  if (orders.data && items.data) return <Months orders={orders.data} items={items.data} />;
  return (
    <Page>
      {failed ? (
        <View style={styles.failed}>
          <ProblemText>{describeError(failed)}</ProblemText>
          <Button
            kind="secondary"
            label="Try again"
            onPress={() => void Promise.all([orders.refetch(), items.refetch()])}
          />
        </View>
      ) : (
        <Waiting />
      )}
    </Page>
  );
}

function Page({ children }: { children: ReactNode }) {
  const { top } = useSafeAreaInsets();
  return (
    <View style={[styles.page, { paddingTop: top + tokens.space.xs }]}>
      <BackHeader onBack={leave} />
      <Text variant="h1" weight="bold" accessibilityRole="header" style={styles.title}>
        Share your month
      </Text>
      {children}
    </View>
  );
}

function Months({ orders, items }: { orders: OrderListRow[]; items: ItemRow[] }) {
  const now = useNow();
  const months = useMemo(() => orderedMonths(orders, new Date(now)), [orders, now]);
  const [picked, setPicked] = useState<string | null>(null);
  const [picking, setPicking] = useState(false);
  const [amounts, setAmounts] = useState(false);
  const month = months.find((known) => known.month === picked)?.month ?? months[0]?.month;
  const facts = useMemo(
    () => (month === undefined ? null : monthFacts(orders, items, month)),
    [orders, items, month],
  );
  const words = useMemo(
    () => facts && posterText(facts, { amounts, now: new Date(now) }),
    [facts, amounts, now],
  );

  const fonts = useFonts(FACES);
  const plate = useImage(PLATE);
  const logo = useImage(LOGO);
  const parts = useMemo(
    () => (fonts && plate && logo ? { fonts, plate, logo } : null),
    [fonts, plate, logo],
  );
  if (words === null) {
    return (
      <Page>
        <Text tone="muted" style={styles.none}>
          There is no month to show yet. Add an invoice first.
        </Text>
      </Page>
    );
  }
  return (
    <ScreenWithSheet
      sheet={
        picking ? (
          <MonthPicker
            months={months}
            selected={month as string}
            onPick={(next) => {
              setPicked(next);
              setPicking(false);
            }}
          />
        ) : null
      }
      onCloseSheet={() => setPicking(false)}
    >
      <Page>
        {/* Anew for each month: a photo still loading must not leave the last month's on the plate. */}
        <Poster key={month} words={words} parts={parts}>
          <View style={styles.choices}>
            {months.length > 1 && (
              <View style={styles.pill}>
                <Pill
                  label={words.title}
                  hint="pick another month"
                  opens
                  onPress={() => setPicking(true)}
                />
              </View>
            )}
            <SwitchRow
              label="Show amounts"
              note="What you spent is on the picture only if you turn this on"
              on={amounts}
              onChange={setAmounts}
            />
          </View>
        </Poster>
      </Page>
    </ScreenWithSheet>
  );
}

type PosterProps = {
  words: PosterWords;
  /** Null while they are being read. */
  parts: Omit<PosterParts, 'photo'> | null;
  /** What can be chosen about it. */
  children: ReactNode;
};

function Poster({ words, parts, children }: PosterProps) {
  const category = words.dish === null ? null : dishCategory(words.dish);
  const photo = useImage(category === null ? null : dishImage(category));
  const ready = parts !== null && (category === null || photo !== null);
  const picture = useMemo(
    () => (ready ? drawPoster(words, { ...parts, photo }) : null),
    [ready, words, parts, photo],
  );
  const share = useCallback(() => (picture ? sharePicture(picture) : Promise.resolve()), [picture]);
  const { busy, error, start } = useSharing(share);
  return (
    <>
      <ScrollView showsVerticalScrollIndicator={false} contentContainerStyle={styles.content}>
        {picture ? (
          <View
            accessible
            accessibilityRole="image"
            accessibilityLabel={Object.values(words).filter(Boolean).join(', ')}
            style={styles.picture}
          >
            <DensityCanvas style={StyleSheet.absoluteFill}>
              <Drawn image={picture} width={WIDTH} height={HEIGHT} />
            </DensityCanvas>
          </View>
        ) : (
          <Waiting />
        )}
        {children}
        {error !== null && <ProblemText>{exportProblem(error)}</ProblemText>}
      </ScrollView>
      <ScreenFooter>
        <Button
          kind="primary"
          label="Share the picture"
          disabled={picture === null}
          loading={busy}
          onPress={() => void start()}
        />
      </ScreenFooter>
    </>
  );
}

const sharePicture = (picture: SkImage): Promise<void> =>
  shareFile({
    name: 'spendish-month.png',
    mimeType: 'image/png',
    title: 'Share your month',
    write: async (file) => {
      await file.write(picture.encodeToBytes());
    },
  });

function Waiting() {
  return (
    <View style={styles.picture} accessible accessibilityLabel="Drawing the picture">
      <Skeleton width={WIDTH} height={HEIGHT} />
    </View>
  );
}

const { file, shown: WIDTH } = tokens.size.poster;
const HEIGHT = (WIDTH * file.height) / file.width;

const styles = StyleSheet.create({
  page: { flex: 1, backgroundColor: tokens.color.ink },
  title: { paddingHorizontal: tokens.space.screen },
  none: { padding: tokens.space.screen },
  failed: { gap: tokens.space.md, padding: tokens.space.screen },
  content: {
    gap: tokens.space.md,
    paddingHorizontal: tokens.space.screen,
    paddingVertical: tokens.space.md,
  },
  picture: {
    alignSelf: 'center',
    width: WIDTH,
    height: HEIGHT,
    borderRadius: tokens.radius.xl,
    borderWidth: tokens.size.hairline,
    borderColor: tokens.color.glassBorder,
    overflow: 'hidden',
  },
  choices: { gap: tokens.space.xs },
  pill: { alignSelf: 'center' },
});
