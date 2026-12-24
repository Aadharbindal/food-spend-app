/**
 * The three meanings a tinted surface can carry, and the colours each uses (v3 kit `.glass`,
 * `.glass-r`, `.glass-g`, `.chip`, `.tag`). Glass cards, chips and the orbiting tags all read
 * this one table, so a tint is decided once.
 *
 * - `neutral`: no money meaning.
 * - `fee`: fees, overspend, warnings (red).
 * - `saving`: money kept, done, an action (emerald).
 */
import type { TextTone } from './primitives/Text';
import { alpha, tokens } from './tokens';

export type Tone = 'neutral' | 'fee' | 'saving';

export type ToneColours = {
  /** Glass gradient, top-left and bottom-right. */
  glass: [string, string];
  /** Flat fill for chips and tags. */
  fill: string;
  border: string;
  text: TextTone;
};

const { color } = tokens;

export const TONES: Record<Tone, ToneColours> = {
  neutral: {
    glass: [color.glassFrom, color.glassTo],
    fill: alpha(color.white, 0.07),
    border: color.glassBorder,
    text: 'bone',
  },
  fee: {
    glass: [alpha(color.red, 0.14), alpha(color.red, 0.05)],
    fill: alpha(color.red, 0.14),
    border: alpha(color.red, 0.32),
    text: 'redOnTint',
  },
  saving: {
    glass: [alpha(color.emerald, 0.14), alpha(color.emerald, 0.04)],
    fill: alpha(color.emerald, 0.13),
    border: alpha(color.emerald, 0.3),
    text: 'emerald',
  },
};
