/** An amount somebody can set, typed or with a slider. Integer paise. */

export type AmountRange = {
  least: number;
  most: number;
  /**
   * The slider, from nothing: it goes to `to`, and for a larger amount to the next whole `grow`.
   * `stride`: how many steps it ticks after.
   */
  slider: { to: number; grow: number; step: number; stride: number };
};

export const inRange = ({ least, most }: AmountRange, amount: number | null): amount is number =>
  amount !== null && amount >= least && amount <= most;

/** Where the slider ends when it has to show this amount. */
export function sliderEnd({ most, slider: { to, grow } }: AmountRange, amount: number): number {
  return Math.min(most, Math.max(to, Math.ceil(amount / grow) * grow));
}
