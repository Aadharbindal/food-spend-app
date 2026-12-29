import { useState } from 'react';
import { Image, StyleSheet, View } from 'react-native';

import { amountsHidden } from '@/lib/amountsHidden';
import { formatCount, formatMonthLong, formatRupees, parseMonth } from '@/lib/format';
import { Text } from '@/ui/primitives/Text';
import { alpha, tokens } from '@/ui/tokens';
import { SteelCard } from '@/ui/visuals/SteelCard';

import type { CardFacts } from './cardFacts';

const LOGO = require('../../../assets/visuals/logo.webp');
const { tile: LARGEST } = tokens.font.maxScale;

export type AccountCardProps = {
  name: string | null;
  /** The month the account was made in; null when not known. */
  since: string | null;
  /** The month of the first order; null while there is none. */
  firstOrder: string | null;
  facts: CardFacts;
  /** The orders are the sample ones. */
  sample: boolean;
};

const monthYear = (month: string) => `${formatMonthLong(month)} ${parseMonth(month).year}`;

/** The user's card: who they are, and on its back what it all came to since the first order. */
export function AccountCard({ name, since, firstOrder, facts, sample }: AccountCardProps) {
  const [turned, setTurned] = useState(false);
  amountsHidden.use(); // The total below is written anew when that changes.
  const title = name ?? 'Your account';
  const member = since === null ? 'Spendish' : `With Spendish since ${monthYear(since)}`;
  // A dash while a number is not known, never a zero.
  const total = facts.spent === undefined ? '–' : formatRupees(facts.spent);
  const about = sample
    ? 'on the sample orders'
    : firstOrder === null
      ? 'on food'
      : `on food since ${monthYear(firstOrder)}`;
  const counts = [
    { count: facts.orders, one: 'order' },
    { count: facts.places, one: 'restaurant' },
    { count: facts.dishes, one: 'dish', many: 'dishes' },
  ].map(({ count, one, many }) => {
    const words = formatCount(count ?? 0, one, many);
    const [number = '', ...unit] = words.split(' ');
    return { number: count === undefined ? '–' : number, unit: unit.join(' '), words };
  });
  const known = facts.orders !== undefined;
  return (
    <SteelCard
      turned={turned}
      onTurn={() => setTurned(!turned)}
      label={
        turned
          ? [`${total} ${about}`, ...(known ? counts.map(({ words }) => words) : [])].join(', ')
          : `${title}. ${member}`
      }
      front={
        <View style={styles.side}>
          <Image source={LOGO} style={styles.logo} fadeDuration={0} />
          <View>
            <Text
              weight="bold"
              numberOfLines={1}
              adjustsFontSizeToFit
              maxFontSizeMultiplier={LARGEST}
              style={styles.name}
            >
              {title}
            </Text>
            <Text variant="small" tone="reading" maxFontSizeMultiplier={LARGEST}>
              {member}
            </Text>
          </View>
        </View>
      }
      back={
        <View style={styles.side}>
          <View>
            <Text variant="hero" tabular numberOfLines={1} maxFontSizeMultiplier={LARGEST}>
              {total}
            </Text>
            <Text variant="small" tone="reading" maxFontSizeMultiplier={LARGEST}>
              {about}
            </Text>
          </View>
          <View style={styles.counts}>
            {counts.map(({ number, unit }) => (
              <View key={unit}>
                <Text variant="h2" tabular maxFontSizeMultiplier={LARGEST}>
                  {number}
                </Text>
                <Text variant="small" tone="reading" maxFontSizeMultiplier={LARGEST}>
                  {unit}
                </Text>
              </View>
            ))}
          </View>
        </View>
      }
    />
  );
}

const { logo, logoEmpty, name } = tokens.size.card;
const styles = StyleSheet.create({
  side: { flex: 1, justifyContent: 'space-between' },
  /** The S itself, not the empty edge of its file, stands in line with the words. */
  logo: { width: logo, height: logo, marginLeft: -logoEmpty },
  /** Raised out of the steel. */
  name: {
    ...tokens.size.h1,
    fontSize: name,
    textShadowColor: alpha(tokens.color.black, 0.9),
    textShadowOffset: { width: 0, height: 1 },
    textShadowRadius: 1,
  },
  counts: { flexDirection: 'row', gap: tokens.space.xl },
});
