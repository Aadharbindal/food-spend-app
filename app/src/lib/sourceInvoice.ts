/** What the invoice an order comes from still needs, and still has. Pure. */
import { parseInstant } from './format';

/** The invoice's state, as far as these ask. */
type Source = { status: string; held_until: string | null };

const DAY_MS = 24 * 60 * 60 * 1000;

/** Whether to ask for a look at the bill. A correction by the user settles it. */
export function needsCheck(source: Source | null, correctedAt: string | null): boolean {
  return source?.status === 'needs_review' && correctedAt === null;
}

/** Whole days until `heldUntil`, the last one counting as 1. */
export function daysLeft(heldUntil: string, now: Date): number {
  return Math.max(0, Math.ceil((parseInstant(heldUntil) - now.getTime()) / DAY_MS));
}

/** Whether its original PDF can still be opened. */
export function pdfKept(source: Pick<Source, 'held_until'> | null, now: Date): boolean {
  return source?.held_until != null && daysLeft(source.held_until, now) > 0;
}
