/**
 * The weeks the user said they ordered nothing in: a week without an invoice may only be one
 * nobody added. Kept on this phone (phoneStore), never sent to us.
 */
import { z } from 'zod';

import { phoneStore } from './phoneStore';

/** Two years of them: older ones change nothing any more. */
const MOST = 104;

/** Mondays, as `indiaDayNumber` counts days. */
const store = phoneStore('spendish-quiet-weeks', 'weeks', z.array(z.int().min(0)).max(MOST));

export const forgetQuietWeeks = store.forget;
export const readQuietWeeks = async (userId: string): Promise<number[]> =>
  (await store.read(userId)) ?? [];

/** Adds one, and gives back all there are now. */
export async function addQuietWeek(userId: string, monday: number): Promise<number[]> {
  const kept = await readQuietWeeks(userId);
  const weeks = [...new Set([...kept, monday])].sort((a, b) => a - b).slice(-MOST);
  await store.save(userId, weeks);
  return weeks;
}
