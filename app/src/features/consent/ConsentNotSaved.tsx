import { ShieldCheck, X } from 'lucide-react-native';
import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';

import type { ApiError } from '@/lib/errors';
import { errorCopy } from '@/lib/errors';
import { Button } from '@/ui/primitives/Button';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { Icon } from '@/ui/primitives/Icon';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { TextLink } from '@/ui/primitives/TextLink';
import { StateScreen } from '@/ui/StateScreen';
import { tokens } from '@/ui/tokens';

export type ConsentNotSavedProps = {
  error: ApiError;
  busy: boolean;
  onRetry: () => void;
  onSignOut: () => void;
  /** Under "Try again": the ways out that need no consent. */
  wayOut: ReactNode;
};

/** The user agreed and is signed in, but the API could not record it. */
export function ConsentNotSaved({ error, busy, onRetry, onSignOut, wayOut }: ConsentNotSavedProps) {
  const { body, action } = errorCopy(error);
  return (
    <StateScreen
      art={<ShieldArt failed />}
      title="Couldn’t save your consent"
      body="You’re signed in, but we couldn’t record that you agreed. Nothing uploads until we do."
      footer={
        action === 'sign_in' ? (
          // The session itself is refused: trying again would only be refused again.
          <Button kind="primary" label="Sign in again" onPress={onSignOut} />
        ) : (
          <>
            <Button kind="primary" label="Try again" loading={busy} onPress={onRetry} />
            {wayOut}
          </>
        )
      }
    >
      <ProblemText>{body}</ProblemText>
    </StateScreen>
  );
}

/**
 * The consent given before the app was closed is on its way. The same screen says if it fails.
 * That can take half a minute, so it has a way out.
 */
export function SavingConsent({ onSignOut }: Pick<ConsentNotSavedProps, 'onSignOut'>) {
  return (
    <StateScreen
      art={<ShieldArt failed={false} />}
      title="Saving your consent"
      body="This takes a moment on a slow connection."
      footer={
        <>
          <Button kind="primary" label="Saving" loading onPress={() => undefined} />
          <TextLink label="Sign out" onPress={onSignOut} />
        </>
      }
    />
  );
}

function ShieldArt({ failed }: { failed: boolean }) {
  return (
    <View>
      <GlassCard style={styles.tile}>
        <Icon icon={ShieldCheck} size="hero" color="muted" />
      </GlassCard>
      {failed && (
        <View style={styles.badge}>
          <Icon icon={X} color="ink" />
        </View>
      )}
    </View>
  );
}

const { tile, badge } = tokens.size.stateTile;
const styles = StyleSheet.create({
  tile: { width: tile, height: tile, alignItems: 'center', justifyContent: 'center' },
  badge: {
    position: 'absolute',
    top: -tokens.space.xs,
    right: -tokens.space.xs,
    width: badge,
    height: badge,
    borderRadius: tokens.radius.md,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: tokens.color.red,
  },
});
