import { useQuery, useQueryClient } from '@tanstack/react-query';

import { useAccount } from '@/features/settings/queries';
import { readName, saveName, type ProfileName } from '@/lib/profileName';

export type Profile = {
  /** `toAsk`: a new user whom nobody has asked for the name yet. */
  state: 'reading' | 'toAsk' | 'known';
  /** Null when the user gave none. */
  name: string | null;
  email: string | null;
  /** For the avatar: of the name, else of the email. Empty while neither is known. */
  initial: string;
  /** Keeps a name, or with null that the user gave none. */
  keepName: (name: string | null) => Promise<void>;
};

/** A phone whose storage cannot be read must not ask on every start. */
const UNREADABLE: ProfileName = { asked: true, name: null };

/** How long an account counts as new. Whoever logs in to an older one is never asked. */
const NEW_FOR_MS = 60 * 60 * 1000;

/** Who is using the app, as far as this phone knows. */
export function useProfile(): Profile {
  const queryClient = useQueryClient();
  const account = useAccount();
  const id = account.data?.id;
  const kept = useQuery({
    queryKey: ['name', id],
    queryFn: () => (id === undefined ? UNREADABLE : readName(id).catch(() => UNREADABLE)),
    enabled: id !== undefined,
    staleTime: Infinity,
  });
  const reading = account.isPending || (id !== undefined && kept.isPending);
  const createdAt = account.data?.createdAt ?? null;
  const isNew = createdAt !== null && account.dataUpdatedAt - createdAt < NEW_FOR_MS;
  const name = kept.data?.name ?? null;
  const email = account.data?.email ?? null;
  return {
    state: reading ? 'reading' : isNew && kept.data?.asked === false ? 'toAsk' : 'known',
    name,
    email,
    initial: initialOf(name ?? email ?? ''),
    keepName: async (next) => {
      if (id === undefined) return;
      // The app goes on with it either way; if it could not be kept, the next start asks again.
      await saveName(id, next).catch(() => undefined);
      queryClient.setQueryData<ProfileName>(['name', id], { asked: true, name: next });
    },
  };
}

/** The first letter, whole also when it is outside the basic plane. */
const initialOf = (text: string): string => (Array.from(text)[0] ?? '').toUpperCase();
