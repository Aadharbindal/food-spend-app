import type { StyleProp, TextStyle } from 'react-native';

import { formatMoney, writeMoney } from '@/lib/format';

import { Text, type TextTone, type TextVariant, type TextWeight } from './Text';

export type MoneySize = 'hero' | 'lg' | 'md' | 'sm';
/** `fee`: fees and overspend (red). `saving`: money kept, discounts (emerald). */
export type MoneyTone = 'default' | 'fee' | 'saving';

export type MoneyProps = {
  /** Integer paise: formatted here and nowhere earlier. */
  paise: number;
  size: MoneySize;
  tone?: MoneyTone;
  /** Also while the user hides amounts: it is being corrected. */
  always?: boolean;
  style?: StyleProp<TextStyle>;
  /** Caps how far the system font size scales the amount, for fixed-size surfaces. */
  maxFontSizeMultiplier?: number;
};

const SIZE: Record<MoneySize, { variant: TextVariant; weight: TextWeight }> = {
  hero: { variant: 'hero', weight: 'extrabold' },
  lg: { variant: 'h2', weight: 'extrabold' },
  md: { variant: 'h3', weight: 'extrabold' },
  sm: { variant: 'body', weight: 'bold' },
};

const TONE: Record<MoneyTone, TextTone> = { default: 'bone', fee: 'red', saving: 'emerald' };

/** An amount of money: Indian grouping, tabular digits, its colour saying what it means. */
export function Money({
  paise,
  size,
  tone = 'default',
  always = false,
  style,
  maxFontSizeMultiplier,
}: MoneyProps) {
  const { variant, weight } = SIZE[size];
  const amount = always ? writeMoney(paise) : formatMoney(paise);
  // Beside the one big number of a screen, its paise step back.
  const [rupees, paisePart] = size === 'hero' ? amount.split('.') : [amount];
  return (
    <Text
      variant={variant}
      weight={weight}
      tone={TONE[tone]}
      tabular
      style={style}
      maxFontSizeMultiplier={maxFontSizeMultiplier}
    >
      {rupees}
      {paisePart !== undefined && (
        <Text
          variant="h2"
          weight="bold"
          tone={TONE[tone] === 'bone' ? 'reading' : TONE[tone]}
          tabular
        >
          .{paisePart}
        </Text>
      )}
    </Text>
  );
}
