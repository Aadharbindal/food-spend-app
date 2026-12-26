/** Where the fees of a month went. Pure. */
import { chargeName } from '@/features/orders/orderText';
import type { FeeCharge } from '@/features/orders/queries';

export type FeePart = { name: string; total: number };

/** More kinds than this would be a bar nobody can read. */
const NAMED = 3;
/** Under a rupee (paise) it is rounding, not a fee worth a line. */
const LEAST = 100;

/** The fees of these orders by kind, the largest first; the small ones are one. */
export function feeParts(charges: readonly FeeCharge[], orderIds: ReadonlySet<string>): FeePart[] {
  const totals = new Map<string, number>();
  for (const charge of charges) {
    if (!orderIds.has(charge.order_id)) continue;
    const name = chargeName(charge);
    totals.set(name, (totals.get(name) ?? 0) + charge.amount);
  }
  const parts = [...totals]
    .map(([name, total]) => ({ name, total }))
    .filter(({ total }) => Math.abs(total) >= LEAST)
    .sort((a, b) => b.total - a.total);
  if (parts.length <= NAMED + 1) return parts;
  const others = parts.slice(NAMED).reduce((sum, { total }) => sum + total, 0);
  return [...parts.slice(0, NAMED), { name: 'Other fees', total: others }];
}
