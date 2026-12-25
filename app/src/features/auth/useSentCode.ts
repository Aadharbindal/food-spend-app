/**
 * The sign-in code under way: where it went and when. People leave the app to read their email, and
 * Android may close it meanwhile, so it is kept in secure storage and the code step opens again.
 * It is gone once the user is signed in, changes the address, or the code's hour is over.
 */
import * as SecureStore from 'expo-secure-store';
import { useCallback, useEffect, useState } from 'react';
import { z } from 'zod';

import { CODE_LIFETIME_MS } from './problemCopy';

const KEY = 'sent-code';

const schema = z.object({
  to: z.email(),
  /** Epoch ms. */
  at: z.number().int().positive(),
  /** For a signed-in user who signs in again, to delete their account. */
  again: z.boolean().optional(),
});
export type SentCode = z.infer<typeof schema>;

/** The stored code if it can still work; anything else is removed. */
async function readSentCode(): Promise<SentCode | null> {
  const stored = await SecureStore.getItemAsync(KEY);
  if (stored === null) return null;
  const age = (code: SentCode) => Date.now() - code.at;
  try {
    const code = schema.parse(JSON.parse(stored));
    // A negative age: the phone's clock was set back, so the time left is not known.
    if (age(code) >= 0 && age(code) < CODE_LIFETIME_MS) return code;
  } catch {
    // Not something this app wrote: removed below.
  }
  await SecureStore.deleteItemAsync(KEY);
  return null;
}

/**
 * Takes the address off the phone; the step on the screen stays. A failure leaves an entry that
 * `readSentCode` drops later.
 */
export function forgetStoredCode(): void {
  void SecureStore.deleteItemAsync(KEY).catch(() => undefined);
}

/** `sentCode` is undefined until the storage has been read. */
export function useSentCode(): {
  sentCode: SentCode | null | undefined;
  setSentCode: (code: SentCode | null) => void;
} {
  const [sentCode, setState] = useState<SentCode | null | undefined>(undefined);

  useEffect(() => {
    void readSentCode()
      .catch(() => null)
      .then(setState);
  }, []);

  const setSentCode = useCallback((code: SentCode | null) => {
    setState(code);
    if (code === null) forgetStoredCode();
    // Without storage the step still works, as long as the app stays open.
    else void SecureStore.setItemAsync(KEY, JSON.stringify(code)).catch(() => undefined);
  }, []);

  // The step stays open after the hour, to ask for a new code; only the stored address goes.
  useEffect(() => {
    if (!sentCode) return;
    const timer = setTimeout(forgetStoredCode, sentCode.at + CODE_LIFETIME_MS - Date.now());
    return () => clearTimeout(timer);
  }, [sentCode]);

  return { sentCode, setSentCode };
}
