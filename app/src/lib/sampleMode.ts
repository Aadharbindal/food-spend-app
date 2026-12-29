/**
 * Whether the app shows invented orders, for somebody who has none yet to look around. In memory
 * only: closing the app ends it, and so do signing out and going to add invoices.
 */
import { createFlag } from './flag';

const { set, use } = createFlag();

export const sampleMode = { start: () => set(true), end: () => set(false) };

export const useSampleMode = use;
