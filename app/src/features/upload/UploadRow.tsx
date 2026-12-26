import { Check, CircleAlert, FileText, X } from 'lucide-react-native';
import { memo } from 'react';
import { StyleSheet, View } from 'react-native';

import { canRetry } from '@/lib/queueItems';
import { cancel, retry, type QueueItem } from '@/lib/uploadQueue';
import { Chip } from '@/ui/primitives/Chip';
import { Icon } from '@/ui/primitives/Icon';
import { IconButton } from '@/ui/primitives/IconButton';
import { Sweep } from '@/ui/primitives/Skeleton';
import { Text } from '@/ui/primitives/Text';
import { TextLink } from '@/ui/primitives/TextLink';
import { TONES, type Tone } from '@/ui/tones';
import { tokens } from '@/ui/tokens';

import { rowText } from './uploadText';

export type UploadRowProps = {
  item: QueueItem;
  /** Its order, once it has been read back. */
  order: Parameters<typeof rowText>[1];
  /** One button on the screen tries everything again, so the row has none. */
  retriedTogether: boolean;
};

const TONE: Record<QueueItem['state'], Tone> = {
  queued: 'neutral',
  uploading: 'neutral',
  done: 'saving',
  failed: 'fee',
};
const GLYPH = { queued: FileText, uploading: FileText, done: Check, failed: CircleAlert };

/** One file: its name, how it stands, and what can be done about it. */
export const UploadRow = memo(function UploadRow({ item, order, retriedTogether }: UploadRowProps) {
  const { id, name, state } = item;
  const { status, chip } = rowText(item, order);
  const colours = TONES[TONE[state]];
  const failed = state === 'failed';
  return (
    <View style={styles.row}>
      <View style={[styles.tile, { backgroundColor: colours.fill }]}>
        <Icon icon={GLYPH[state]} color={failed ? 'red' : state === 'done' ? 'emerald' : 'muted'} />
      </View>
      <View style={styles.text}>
        <View
          accessible
          accessibilityLabel={[name, chip?.label, status].filter(Boolean).join(', ')}
        >
          <Text variant="h3" numberOfLines={1}>
            {name}
          </Text>
          <Text variant="small" tone={failed ? 'redOnTint' : 'muted'} tabular>
            {status}
          </Text>
          {state === 'uploading' && (
            <View style={styles.track}>
              <Sweep color={tokens.color.emerald} />
            </View>
          )}
        </View>
        {canRetry(item) && !retriedTogether && (
          <TextLink label="Try again" align="start" onPress={() => retry(id)} />
        )}
      </View>
      {chip && (
        <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
          <Chip {...chip} />
        </View>
      )}
      {state !== 'done' && (
        <IconButton icon={X} label={`Remove ${name}`} onPress={() => cancel(id)} />
      )}
    </View>
  );
});

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.sm,
    paddingVertical: tokens.space.xs,
    paddingHorizontal: tokens.space.screen,
  },
  tile: {
    width: tokens.size.touchTarget,
    height: tokens.size.touchTarget,
    borderRadius: tokens.radius.md,
    alignItems: 'center',
    justifyContent: 'center',
  },
  text: { flex: 1 },
  track: {
    height: tokens.size.grabber.height,
    borderRadius: tokens.radius.xs,
    marginTop: tokens.space.xxs,
    backgroundColor: tokens.color.skeletonHighlight,
    overflow: 'hidden',
  },
});
