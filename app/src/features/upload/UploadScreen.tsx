import { FlashList } from '@shopify/flash-list';
import { router, useIsFocused } from 'expo-router';
import { Clock, X } from 'lucide-react-native';
import { useCallback, useEffect, useMemo, useRef } from 'react';
import { StyleSheet, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useOrders } from '@/features/orders/queries';
import { GuideLink } from '@/features/settings/GuideLink';
import { leave } from '@/lib/leave';
import { sampleMode } from '@/lib/sampleMode';
import { useServerStarting, wakeServer } from '@/lib/serverWake';
import {
  finishBatch,
  isFinished,
  retryAll,
  useUploadQueue,
  type QueueItem,
} from '@/lib/uploadQueue';
import { Banner } from '@/ui/primitives/Banner';
import { Button } from '@/ui/primitives/Button';
import { IconButton } from '@/ui/primitives/IconButton';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Text } from '@/ui/primitives/Text';
import { ScreenFooter } from '@/ui/ScreenFooter';
import { tokens } from '@/ui/tokens';
import { InvoicePaper } from '@/ui/visuals/InvoicePaper';

import { usePicker } from './pickInvoices';
import { ShareNotice } from './ShareNotice';
import { UploadNotice } from './UploadNotice';
import { UploadRow } from './UploadRow';
import { isAllFailed, settledCount, uploadHeading } from './uploadText';
import { useShareNews } from './useShareNews';
import { isServerDown } from './whyStopped';

/** Upload (screen 7): choosing invoices, and how each file is getting on. */
export function UploadScreen() {
  const insets = useSafeAreaInsets();
  const queue = useUploadQueue();
  const { items, adding } = queue;
  const { pick, failed } = usePicker();
  const orders = useOrders().data;
  const orderOf = useMemo(() => new Map(orders?.map((order) => [order.id, order])), [orders]);
  const busy = !isFinished(queue);
  const serverDown = busy && isServerDown(queue);
  const serverStarting = useServerStarting();
  useEffect(wakeServer, []);
  // Whoever adds their own orders is done looking around.
  useEffect(() => sampleMode.end(), []);
  const summedUp = useSumUpWhen(!busy && items.some(({ state }) => state === 'done'));
  const news = useShareNews(summedUp);
  // With files on the list the title is about them, and a notice tells of the share.
  const nothingShared =
    news !== null &&
    news.unusable > 0 &&
    news.added + news.known + news.unreadable + items.length === 0;

  const renderRow = useCallback(
    ({ item }: { item: QueueItem }) => (
      <UploadRow item={item} order={orderOf.get(item.orderId ?? '')} retriedTogether={serverDown} />
    ),
    [orderOf, serverDown],
  );
  return (
    <View style={styles.screen}>
      <FlashList
        showsVerticalScrollIndicator={false}
        testID="upload-list"
        data={items}
        renderItem={renderRow}
        keyExtractor={({ id }) => id}
        extraData={renderRow}
        ListHeaderComponent={
          <View style={{ paddingTop: insets.top }}>
            {isAllFailed(queue) ? <View style={styles.noStage} /> : <PaperStage items={items} />}
            <View style={styles.header}>
              <UploadTitle nothingShared={nothingShared} />
              {serverStarting && (
                <Banner icon={Clock} message="Starting our server. This can take a minute." />
              )}
              {busy && <UploadNotice {...queue} />}
              {!nothingShared && <ShareNotice news={news} />}
              {failed && <ProblemText>Your files couldn’t be opened. Try again.</ProblemText>}
            </View>
          </View>
        }
      />
      <ScreenFooter>
        {busy ? (
          <>
            <Text variant="small" tone="muted" style={styles.centred}>
              You can leave this screen. Uploads continue while the app is open.
            </Text>
            {serverDown && <Button kind="primary" label="Try again" onPress={retryAll} />}
            <Button kind="secondary" label="Choose PDFs" disabled={adding} onPress={pick} />
          </>
        ) : (
          <>
            <Button kind="primary" label="Choose PDFs" onPress={pick} />
            {items.length === 0 && <GuideLink />}
          </>
        )}
      </ScreenFooter>
      <View style={[styles.close, { top: insets.top + tokens.space.xs }]}>
        <IconButton icon={X} label="Close" onPress={leave} />
      </View>
    </View>
  );
}

/** One sheet drops for each file that is done; with no files yet the pile drops by itself. */
function PaperStage({ items }: { items: readonly QueueItem[] }) {
  const { height: window } = useWindowDimensions();
  const { height, share } = tokens.size.paper.drop;
  const driven = items.length === 0 ? {} : { sheets: items.length, progress: settledCount(items) };
  return (
    <View style={{ height: Math.min(height, window * share) }}>
      <InvoicePaper scene="drop" {...driven} />
    </View>
  );
}

function UploadTitle({ nothingShared }: { nothingShared: boolean }) {
  const queue = useUploadQueue();
  const { title, progress } = uploadHeading(queue);
  return (
    <View style={styles.title}>
      <Text variant="h1" accessibilityRole="header">
        {nothingShared ? 'No invoice in what you shared' : title}
      </Text>
      {progress !== null && (
        <Text variant="small" tone="muted" tabular accessibilityLiveRegion="polite">
          {progress}
        </Text>
      )}
      {queue.items.length === 0 && !queue.adding && (
        <Text tone="muted">
          {nothingShared
            ? 'Share the invoice PDF from Zomato, Swiggy or Toing, or choose PDFs here.'
            : 'Choose the PDF invoices of your Zomato, Swiggy and Toing orders. For Swiggy and Toing, also add the “order delivered” email saved as a PDF: only it has what you paid after coupons. Nothing is counted twice. Up to 5 MB each.'}
        </Text>
      )}
    </View>
  );
}

/**
 * The last file is done: on to what they added. Only from here, never out of another screen.
 * Returns how to ask whether that has happened.
 */
function useSumUpWhen(finished: boolean): () => boolean {
  const focused = useIsFocused();
  const summedUp = useRef(false);
  useEffect(() => {
    if (!finished || !focused) return;
    summedUp.current = true;
    finishBatch();
    router.replace('/upload-done');
  }, [finished, focused]);
  return useCallback(() => summedUp.current, []);
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: tokens.color.ink },
  header: {
    gap: tokens.space.md,
    paddingHorizontal: tokens.space.screen,
    paddingBottom: tokens.space.md,
  },
  /** Nothing goes in any more: only the room the close button needs. */
  noStage: { height: tokens.size.touchTarget + tokens.space.xs * 2 },
  title: { gap: tokens.space.xs },
  centred: { textAlign: 'center' },
  close: { position: 'absolute', right: tokens.space.corner },
});
