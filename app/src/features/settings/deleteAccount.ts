import { z } from 'zod';

import { accountExists } from '@/features/auth/signIn';
import { apiFetch } from '@/lib/api';
import { ApiError } from '@/lib/errors';

import { deletionSent, notDeleted } from './deletionSent';

/**
 * Deletes this user's account and everything it holds; `reauth_required` when they have to sign in
 * again first. Safe to repeat: it finishes what an earlier call began, also one whose answer was
 * lost. It is only ever sent as this user, whoever is signed in by then.
 *
 * The API looks at the age of the sign-in before anything else, so it asks for a new one also when
 * the account is gone already. Nobody can sign in to that, so the sign-in service is asked first.
 */
export async function deleteAccount(userId: string): Promise<'deleted' | 'reauth_required'> {
  const wasRefused = deletionSent(userId);
  try {
    await apiFetch('/v1/me', { schema: z.undefined(), method: 'DELETE', sender: userId });
    return 'deleted';
  } catch (error) {
    if (!(error instanceof ApiError) || error.code !== 'reauth_required') {
      if (isRefusal(error)) wasRefused();
      throw error;
    }
    if (await isGone()) return 'deleted';
    notDeleted();
    return 'reauth_required';
  }
}

/** The API turned the request down. After a 5xx it may have begun, and it finishes that later. */
function isRefusal(error: unknown): boolean {
  return error instanceof ApiError && error.status >= 400 && error.status < 500;
}

async function isGone(): Promise<boolean> {
  try {
    return !(await accountExists());
  } catch {
    // No clear answer: as unknown as when the API's own answer is lost.
    throw new ApiError('network', 0);
  }
}
