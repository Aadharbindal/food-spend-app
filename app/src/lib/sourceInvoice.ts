/** What the invoices an order comes from (one for each of its bills) still need and have. Pure. */
import { parseInstant } from './format';

/** The invoice's state, as far as these ask. */
type Source = { status: string; held_until: string | null };

const DAY_MS = 24 * 60 * 60 * 1000;

/** Whether to ask for a look at the bill. A correction by the user settles it. */
export function needsCheck(sources: readonly Source[], correctedAt: string | null): boolean {
  return correctedAt === null && sources.some(({ status }) => status === 'needs_review');
}

/** Whole days until `heldUntil`, the last one counting as 1. */
export function daysLeft(heldUntil: string, now: Date): number {
  return Math.max(0, Math.ceil((parseInstant(heldUntil) - now.getTime()) / DAY_MS));
}

/** The one whose original PDF can be opened the longest; null when none can be any more. */
export function longestKept<Held extends Pick<Source, 'held_until'>>(
  sources: readonly Held[],
  now: Date,
): Held | null {
  const end = ({ held_until }: Held) => (held_until === null ? 0 : parseInstant(held_until));
  const [longest] = [...sources].sort((a, b) => end(b) - end(a));
  return longest !== undefined && end(longest) > now.getTime() ? longest : null;
}

/** Whether an original PDF can still be opened. */
export function pdfKept(sources: readonly Pick<Source, 'held_until'>[], now: Date): boolean {
  return longestKept(sources, now) !== null;
}
