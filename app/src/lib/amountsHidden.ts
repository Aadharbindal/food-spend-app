/**
 * Whether amounts read `₹••••` (lib/format does it). The setting itself is the account's
 * (lib/phoneSettings); this is what the app goes by, so that what formats an amount can ask.
 */
import { createFlag } from './flag';

export const amountsHidden = createFlag();
