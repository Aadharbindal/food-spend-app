import { router } from 'expo-router';
import { Pressable, StyleSheet, View } from 'react-native';

import { useProfile } from '@/features/account/useProfile';
import type { Period } from '@/lib/summary';
import { Avatar } from '@/ui/primitives/Avatar';
import { Pill } from '@/ui/primitives/Pill';
import { dimmed } from '@/ui/primitives/pressed';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

import { greeting, periodName } from './homeText';

export type HomeTopProps = { now: number; period: Period; onPickMonth: () => void };

/** Whose app this is, which opens Account, and the month the page is about, which can be changed. */
export function HomeTop({ now, period, onPickMonth }: HomeTopProps) {
  const { name, initial } = useProfile();
  const hello = greeting(now);
  return (
    <View style={styles.top}>
      <Pressable
        onPress={() => router.navigate('/account')}
        accessibilityRole="button"
        accessibilityLabel={`${[hello, name].filter(Boolean).join(', ')}. Your account`}
        style={(state) => [styles.who, dimmed(state)]}
      >
        <Avatar size="small" initial={initial} />
        <View style={styles.words}>
          <Text
            variant={name === null ? 'h3' : 'small'}
            tone={name === null ? 'bone' : 'muted'}
            numberOfLines={1}
          >
            {hello}
          </Text>
          {name !== null && (
            <Text variant="readingTitle" numberOfLines={1}>
              {name}
            </Text>
          )}
        </View>
      </Pressable>
      <Pill opens label={periodName(period)} hint="pick a month" onPress={onPickMonth} />
    </View>
  );
}

const styles = StyleSheet.create({
  top: {
    // Over the light of the day, which reaches up behind it.
    zIndex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.sm,
    paddingHorizontal: tokens.space.screen,
    paddingTop: tokens.space.xxs,
    paddingBottom: tokens.space.sm,
  },
  who: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: tokens.space.sm },
  words: { flex: 1 },
});
