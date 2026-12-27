/**
 * What the user wants to be called. It stays on this phone, encrypted, with the ID of the user it
 * is the name of: we never get it. Whoever skipped the question is not asked again.
 */
import * as SecureStore from 'expo-secure-store';
import { z } from 'zod';

const KEY = 'spendish-name';
export const NAME_MAX = 40;

const schema = z.object({ userId: z.string(), name: z.string().min(1).max(NAME_MAX).nullable() });

/** `asked: false`: the user has not been asked yet. `name` is null when they skipped it. */
export type ProfileName = { asked: boolean; name: string | null };

/** The name without stray spaces; null when nothing is left. */
export function cleanName(typed: string): string | null {
  const name = typed.trim().replace(/\s+/g, ' ');
  return name === '' ? null : name;
}

export async function readName(userId: string): Promise<ProfileName> {
  const stored = await SecureStore.getItemAsync(KEY);
  if (stored === null) return { asked: false, name: null };
  try {
    const kept = schema.parse(JSON.parse(stored));
    return kept.userId === userId ? { asked: true, name: kept.name } : { asked: false, name: null };
  } catch {
    return { asked: false, name: null };
  }
}

export async function saveName(userId: string, name: string | null): Promise<void> {
  await SecureStore.setItemAsync(KEY, JSON.stringify({ userId, name }));
}

export async function forgetName(): Promise<void> {
  await SecureStore.deleteItemAsync(KEY);
}
