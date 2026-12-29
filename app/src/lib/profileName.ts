/** What the user wants to be called (phoneStore). Whoever skipped the question is not asked again. */
import { z } from 'zod';

import { phoneStore } from './phoneStore';

export const NAME_MAX = 40;

const store = phoneStore('spendish-name', 'name', z.string().min(1).max(NAME_MAX).nullable());

/** `asked: false`: the user has not been asked yet. `name` is null when they skipped it. */
export type ProfileName = { asked: boolean; name: string | null };

/** The name without stray spaces; null when nothing is left. */
export function cleanName(typed: string): string | null {
  const name = typed.trim().replace(/\s+/g, ' ');
  return name === '' ? null : name;
}

export async function readName(userId: string): Promise<ProfileName> {
  const name = await store.read(userId);
  return name === undefined ? { asked: false, name: null } : { asked: true, name };
}

export const { save: saveName, forget: forgetName } = store;
