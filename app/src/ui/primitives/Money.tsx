import type { StyleProp, TextStyle } from 'react-native';

import { formatMoney } from '@/lib/format';

import { Text, type TextTone, type TextVariant, type TextWeight } from './Text';

export type MoneySize = 'hero' | 'lg' | 'md' | 'sm';
/** `fee`: fees and overspend (red). `saving`: money kept, discounts (emerald). */
export type MoneyTone = 'default' | 'fee' | 'saving';

export type MoneyProps = {
  /** Integer paise: formatted here and nowhere earlier. */
  paise: number;
  size: MoneySize;
  tone?: MoneyTone;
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
export function Money({ paise, size, tone = 'default', style, maxFontSizeMultiplier }: MoneyProps) {
  const { variant, weight } = SIZE[size];
  return (
    <Text
      variant={variant}
      weight={weight}
      tone={TONE[tone]}
      tabular
      style={style}
      maxFontSizeMultiplier={maxFontSizeMultiplier}
    >
      {formatMoney(paise)}
    </Text>
  );
}
