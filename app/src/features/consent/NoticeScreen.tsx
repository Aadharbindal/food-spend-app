import { router } from 'expo-router';
import { ArrowLeft } from 'lucide-react-native';
import { useMemo } from 'react';
import {
  Pressable,
  ScrollView,
  StyleSheet,
  View,
  type NativeScrollEvent,
  type NativeSyntheticEvent,
} from 'react-native';
import Animated, { useAnimatedStyle, useSharedValue } from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { NOTICE } from '@/lib/notice';
import { Icon } from '@/ui/primitives/Icon';
import { dimmed } from '@/ui/primitives/pressed';
import { Text, type TextProps } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

import { parseMarkdown, type Block, type Span } from './markdown';

type Scrolled = {
  contentOffset: { y: number };
  contentSize: { height: number };
  layoutMeasurement: { height: number };
};

/** How much of the text has gone by, 0 to 1. A text that fits the screen is all read. */
export function fractionRead({ contentOffset, contentSize, layoutMeasurement }: Scrolled): number {
  const scrollable = contentSize.height - layoutMeasurement.height;
  return scrollable > 0 ? Math.min(1, Math.max(0, contentOffset.y / scrollable)) : 1;
}

/** The privacy notice (screen 10): the bundled text, whole, with a line that shows how far. */
export function NoticeScreen() {
  const insets = useSafeAreaInsets();
  const blocks = useMemo(() => parseMarkdown(NOTICE.text), []);
  const read = useSharedValue(0);
  const line = useAnimatedStyle(() => ({ transform: [{ scaleX: read.value }] }));

  const onScroll = ({ nativeEvent }: NativeSyntheticEvent<NativeScrollEvent>) =>
    read.set(fractionRead(nativeEvent));

  return (
    <View style={[styles.screen, { paddingTop: insets.top }]}>
      <Animated.View style={[styles.line, line]} />
      <Pressable
        onPress={leave}
        accessibilityRole="button"
        accessibilityLabel="Back"
        style={(state) => [styles.back, dimmed(state)]}
      >
        <Icon icon={ArrowLeft} size="large" />
      </Pressable>
      <ScrollView
        onScroll={onScroll}
        contentContainerStyle={[
          styles.content,
          { paddingBottom: insets.bottom + tokens.space.xxxl },
        ]}
      >
        {blocks.map((block, index) => (
          <BlockView key={index} block={block} />
        ))}
      </ScrollView>
    </View>
  );
}

/** Back to where the notice was opened, or to the start if the app was opened on it. */
function leave(): void {
  if (router.canGoBack()) router.back();
  else router.replace('/');
}

const READING = { variant: 'reading', tone: 'reading' } as const;

function BlockView({ block }: { block: Block }) {
  switch (block.kind) {
    case 'heading':
      return (
        <Spans
          spans={block.spans}
          variant={block.level === 1 ? 'h1' : 'readingTitle'}
          weight="bold"
          accessibilityRole="header"
          style={block.level === 2 && styles.section}
        />
      );
    case 'paragraph':
      return <Spans spans={block.spans} {...READING} />;
    case 'item':
      return (
        <View style={styles.item} accessible>
          <Text {...READING} tone="muted" tabular style={styles.marker}>
            {block.marker}
          </Text>
          <Spans spans={block.spans} {...READING} style={styles.itemText} />
        </View>
      );
    case 'table':
      return <TableView header={block.header} rows={block.rows} />;
  }
}

/** A table on a narrow screen: each row under its first cell, the other cells under their headers. */
function TableView({ header, rows }: { header: Span[][]; rows: Span[][][] }) {
  return (
    <View>
      {rows.map(([first = [], ...cells], index) => (
        <View key={index} style={styles.row} accessible>
          <Spans spans={first} variant="reading" weight="semibold" />
          {cells.map((cell, column) => (
            <View key={column}>
              <Spans spans={header[column + 1] ?? []} variant="small" tone="muted" />
              <Spans spans={cell} {...READING} />
            </View>
          ))}
        </View>
      ))}
    </View>
  );
}

function Spans({ spans, ...text }: { spans: Span[] } & Omit<TextProps, 'children'>) {
  return (
    <Text {...text}>
      {spans.map(({ text: words, bold }, index) =>
        bold ? (
          <Text key={index} variant={text.variant} weight="bold">
            {words}
          </Text>
        ) : (
          words
        ),
      )}
    </Text>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: tokens.color.ink },
  line: {
    height: tokens.size.readingLine,
    backgroundColor: tokens.color.bone,
    transformOrigin: 'left',
  },
  back: {
    width: tokens.size.touchTarget,
    height: tokens.size.touchTarget,
    marginLeft: tokens.space.sm,
    alignItems: 'center',
    justifyContent: 'center',
  },
  content: { paddingHorizontal: tokens.space.xl, gap: tokens.space.sm },
  section: { marginTop: tokens.space.md },
  item: { flexDirection: 'row', gap: tokens.space.xs },
  /** One width for every number, so the texts line up; a larger font may push it wider. */
  marker: { minWidth: tokens.space.xl },
  itemText: { flex: 1 },
  row: {
    gap: tokens.space.xs,
    paddingVertical: tokens.space.sm,
    borderTopWidth: tokens.size.hairline,
    borderColor: tokens.color.graphite,
  },
});
