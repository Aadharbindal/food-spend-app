import { Text as NativeText, type TextProps as NativeTextProps } from 'react-native';

import { tokens } from '../tokens';

export type TextVariant =
  | 'display'
  | 'hero'
  | 'h1'
  | 'h2'
  | 'h3'
  | 'readingTitle'
  | 'reading'
  | 'body'
  | 'small'
  | 'caption'
  | 'overline';

/** Colours text may use: the ones that pass WCAG AA on the app's surfaces (tokens.test.ts). */
export type TextTone =
  'bone' | 'reading' | 'muted' | 'emerald' | 'red' | 'redOnTint' | 'onEmerald' | 'ink';

export type TextWeight = keyof typeof tokens.font.weight;

export type TextProps = NativeTextProps & {
  variant?: TextVariant;
  tone?: TextTone;
  weight?: TextWeight;
  /** Tabular figures, so digits line up: every money value sets this. */
  tabular?: boolean;
};

const DEFAULT_WEIGHT: Record<TextVariant, TextWeight> = {
  display: 'bold',
  hero: 'extrabold',
  h1: 'extrabold',
  h2: 'extrabold',
  h3: 'bold',
  readingTitle: 'bold',
  reading: 'regular',
  body: 'regular',
  small: 'regular',
  caption: 'regular',
  overline: 'semibold',
};

/** The app's text: Geist on the type scale, in a token colour. Overlines are upper case. */
export function Text({
  variant = 'body',
  tone = 'bone',
  weight,
  tabular = false,
  style,
  ...rest
}: TextProps) {
  return (
    <NativeText
      {...rest}
      style={[
        tokens.size[variant],
        {
          fontFamily: tokens.font.family,
          fontWeight: tokens.font.weight[weight ?? DEFAULT_WEIGHT[variant]],
          color: tokens.color[tone],
        },
        variant === 'overline' && { textTransform: 'uppercase' },
        tabular && { fontVariant: [...tokens.font.tabularNums] },
        style,
      ]}
    />
  );
}
