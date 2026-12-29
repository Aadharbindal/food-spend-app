import { notificationAsync, NotificationFeedbackType } from 'expo-haptics';
import { useEffect } from 'react';
import { StyleSheet, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Text } from '@/ui/primitives/Text';
import { useMotionPolicy } from '@/ui/motion/useMotionPolicy';
import { tokens } from '@/ui/tokens';
import { SuccessTile } from '@/ui/visuals/SuccessTile';

export type SignedInProps = {
  /** The address the code went to; not known after Google. */
  as?: string | undefined;
  /** It has been seen: the app may open. */
  onSeen: () => void;
};

const { height, least, share } = tokens.size.successTile;
const NO_PHOTOS: never[] = [];

/** The code was right: a moment to see it, while the app gets ready behind it. */
export function SignedIn({ as, onSeen }: SignedInProps) {
  const insets = useSafeAreaInsets();
  const { height: window } = useWindowDimensions();
  const { reduced } = useMotionPolicy();
  useEffect(() => {
    if (!reduced) return;
    const timer = setTimeout(onSeen, tokens.motion.signedIn.still);
    return () => clearTimeout(timer);
  }, [reduced, onSeen]);
  useEffect(() => {
    // A phone without a vibrator has nothing to say about it.
    notificationAsync(NotificationFeedbackType.Success).catch(() => undefined);
  }, []);
  return (
    <View style={[styles.screen, { paddingBottom: insets.top + tokens.space.xxxl }]}>
      <SuccessTile
        images={NO_PHOTOS}
        playKey="signed-in"
        onShone={onSeen}
        height={Math.min(height, Math.max(least, window * share))}
      />
      <View style={styles.words} accessibilityLiveRegion="polite">
        <Text variant="display" accessibilityRole="header" style={styles.centred}>
          You’re in
        </Text>
        <Text tone="muted" style={styles.centred}>
          {as === undefined ? (
            'Opening Spendish'
          ) : (
            <>
              Signed in as <Text weight="semibold">{as}</Text>
            </>
          )}
        </Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, justifyContent: 'center', backgroundColor: tokens.color.ink },
  words: { gap: tokens.space.xs, paddingHorizontal: tokens.space.screen },
  centred: { textAlign: 'center' },
});
