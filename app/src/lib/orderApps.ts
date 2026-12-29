/** Which app an order was made in, by the name on its icon. Pure. */
import type { Enums } from '@/types/database';

import { choicesBy, type Choice } from './choices';

export type MadeIn = { platform: string; brand: string | null };

/** The server may know newer ones than this version of the app, so a lookup can find nothing. */
type Names<Known extends string> = Readonly<Record<Known, string>> & {
  readonly [newer: string]: string | undefined;
};
const PLATFORMS: Names<Enums<'platform'>> = { zomato: 'Zomato', swiggy: 'Swiggy' };
/** Apps whose bills another platform writes: Swiggy Limited does for Toing. */
const BRANDS: Names<Enums<'order_brand'>> = { toing: 'Toing' };

export function orderApp({ platform, brand }: MadeIn): string {
  return (brand === null ? undefined : BRANDS[brand]) ?? PLATFORMS[platform] ?? 'Another app';
}

/** The apps somebody can choose from, with what went to each. */
export function knownApps(orders: readonly (MadeIn & { grand_total: number })[]): Choice[] {
  return choicesBy(orders, orderApp);
}
