import { allowScreenCaptureAsync, preventScreenCaptureAsync } from 'expo-screen-capture';
import { useEffect, type ReactNode } from 'react';
import { BackHandler, Image, Keyboard, StyleSheet, View } from 'react-native';

import { useAuthGate } from '@/features/auth/AuthGate';
import { Button } from '@/ui/primitives/Button';
import { Glow } from '@/ui/primitives/Glow';
import { Text } from '@/ui/primitives/Text';
import { TextLink } from '@/ui/primitives/TextLink';
import { ScreenFooter } from '@/ui/ScreenFooter';
import { tokens } from '@/ui/tokens';

import { useAppLock, type AppLock } from './useAppLock';

const LOGO = require('../../../assets/visuals/logo.webp');
const LOCK = 'app-lock';

export type LockedAppProps = {
  /** Whether the user has turned the lock on; undefined while that is being read. */
  enabled: boolean | undefined;
  children: ReactNode;
};

/** The app behind the phone's own lock. What was open stays open under it, unseen. */
export function LockedApp({ enabled, children }: LockedAppProps) {
  const { restored } = useAuthGate();
  const lock = useAppLock(enabled, !restored);
  const covered = lock.state !== 'open';
  // Neither among the open apps nor in a screenshot, also in the moment before it locks.
  useEffect(() => {
    if (enabled !== true) return;
    void preventScreenCaptureAsync(LOCK).catch(() => undefined);
    return () => void allowScreenCaptureAsync(LOCK).catch(() => undefined);
  }, [enabled]);
  return (
    <View style={styles.fill}>
      <View
        style={styles.fill}
        importantForAccessibility={covered ? 'no-hide-descendants' : 'auto'}
        accessibilityElementsHidden={covered}
      >
        {children}
      </View>
      {covered && (
        <View style={styles.cover} testID="lock-cover">
          {lock.state === 'locked' && <LockScreen {...lock} />}
        </View>
      )}
    </View>
  );
}

function LockScreen({ refused, unlock }: AppLock) {
  const { signOut } = useAuthGate();
  useEffect(() => {
    Keyboard.dismiss();
    // Back must not walk through the screens underneath.
    const back = BackHandler.addEventListener('hardwareBackPress', () => {
      BackHandler.exitApp();
      return true;
    });
    return () => back.remove();
  }, []);
  return (
    <>
      <Glow />
      <View style={styles.middle}>
        <Image source={LOGO} style={styles.logo} fadeDuration={0} />
        <Text variant="h1" weight="bold" accessibilityRole="header" style={styles.centred}>
          Spendish is locked
        </Text>
        <Text tone="muted" style={styles.centred}>
          Use the phone’s fingerprint, face or PIN.
        </Text>
      </View>
      <ScreenFooter>
        <Button kind="primary" label="Unlock" onPress={() => void unlock()} />
        {refused && <TextLink label="Sign out" onPress={() => void signOut()} />}
      </ScreenFooter>
    </>
  );
}

const { lockLogo } = tokens.size;
const styles = StyleSheet.create({
  fill: { flex: 1 },
  cover: { ...StyleSheet.absoluteFill, backgroundColor: tokens.color.ink },
  middle: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: tokens.space.xs,
    paddingHorizontal: tokens.space.screen,
  },
  logo: { width: lockLogo, height: lockLogo, marginBottom: tokens.space.lg },
  centred: { textAlign: 'center' },
});
