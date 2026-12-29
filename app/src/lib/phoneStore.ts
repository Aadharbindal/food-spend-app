/**
 * One small value that stays on this phone, encrypted, with the ID of the user it is of: we never
 * get it. It survives a sign-out, so whoever comes back finds it, and another user never sees it.
 */
import * as SecureStore from 'expo-secure-store';
import { z } from 'zod';

const ownerSchema = z.looseObject({ userId: z.string() });

export type PhoneStore<Value> = {
  /** Undefined when nothing is kept for this user, or it cannot be understood. */
  read: (userId: string) => Promise<Value | undefined>;
  save: (userId: string, value: Value) => Promise<void>;
  forget: () => Promise<void>;
};

/** @param field what the value is called in the stored entry */
export function phoneStore<Value>(
  key: string,
  field: string,
  schema: z.ZodType<Value>,
): PhoneStore<Value> {
  return {
    read: async (userId) => {
      const stored = await SecureStore.getItemAsync(key);
      if (stored === null) return undefined;
      try {
        const kept = ownerSchema.parse(JSON.parse(stored));
        return kept.userId === userId ? schema.parse(kept[field]) : undefined;
      } catch {
        return undefined;
      }
    },
    save: (userId, value) =>
      SecureStore.setItemAsync(key, JSON.stringify({ userId, [field]: value })),
    forget: () => SecureStore.deleteItemAsync(key),
  };
}
