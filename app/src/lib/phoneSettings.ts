/**
 * How the app behaves on this phone for one account (phoneStore): never sent to us. It waits for
 * the user when they sign out, and goes with the account.
 */
import { z } from 'zod';

import { phoneStore } from './phoneStore';

const reminderSchema = z.object({
  /** 0 is Sunday, as `Date` counts them. */
  weekday: z.int().min(0).max(6),
  hour: z.int().min(0).max(23),
  minute: z.int().min(0).max(59),
});

/** When the weekly reminder comes, by the phone's clock. */
export type ReminderTime = z.infer<typeof reminderSchema>;

export type PhoneSettings = {
  /** The app asks for the phone's fingerprint, face or PIN. */
  locked: boolean;
  amountsHidden: boolean;
  /** Null: no reminder. */
  reminder: ReminderTime | null;
  /** It may name amounts, also on a locked screen. */
  reminderAmounts: boolean;
};

export const NO_SETTINGS: PhoneSettings = {
  locked: false,
  amountsHidden: false,
  reminder: null,
  reminderAmounts: false,
};

// Each part falls back by itself: one that makes no sense must not turn the lock off.
const settingsSchema: z.ZodType<PhoneSettings> = z.object({
  locked: z.boolean().catch(false),
  amountsHidden: z.boolean().catch(false),
  reminder: reminderSchema.nullable().catch(null),
  reminderAmounts: z.boolean().catch(false),
});

const store = phoneStore('spendish-settings', 'settings', settingsSchema);

export const saveSettings = store.save;
export const forgetSettings = store.forget;
/** Rejects when the phone's storage does not answer: that is not the same as no settings. */
export const readSettings = async (userId: string): Promise<PhoneSettings> =>
  (await store.read(userId)) ?? NO_SETTINGS;
