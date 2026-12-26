import type { ReactNode } from 'react';

import { useAuthGate } from '@/features/auth/AuthGate';
import { TextLink } from '@/ui/primitives/TextLink';
import { ScreenWithSheet } from '@/ui/ScreenWithSheet';

import { DeleteAccountSheet } from './DeleteAccountSheet';
import { useAccount, useAccountCounts } from './queries';
import { useDeleteAccount } from './useDeleteAccount';

/**
 * A screen that keeps a signed-in user out of the app. `children` places the two ways out that stay
 * open all the same: signing out, and deleting the account, as the privacy notice promises
 * (section 8).
 */
export function WayOutScreen({ children }: { children: (wayOut: ReactNode) => ReactNode }) {
  const { signOut } = useAuthGate();
  const account = useAccount().data ?? null;
  const counts = useAccountCounts();
  const deletion = useDeleteAccount(account?.id);
  return (
    <ScreenWithSheet
      onCloseSheet={deletion.close}
      sheet={
        deletion.state.at === 'closed' ? null : (
          <DeleteAccountSheet
            deletion={deletion}
            email={account?.email ?? ''}
            counts={counts.data}
          />
        )
      }
    >
      {children(
        <>
          <TextLink label="Sign out" onPress={() => void signOut()} />
          <TextLink label="Delete account" disabled={account === null} onPress={deletion.ask} />
        </>,
      )}
    </ScreenWithSheet>
  );
}
