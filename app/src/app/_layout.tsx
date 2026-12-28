import { QueryClientProvider } from '@tanstack/react-query';
import { router, SplashScreen, Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { useEffect, useState } from 'react';

import { AuthGateProvider, useAuthGate, type GatePhase } from '@/features/auth/AuthGate';
import type { SentCode } from '@/features/auth/useSentCode';
import { AppError } from '@/features/errors/ErrorScreens';
import { LaunchFilm } from '@/features/launch/LaunchFilm';
import { keepExportsClear } from '@/features/settings/dataExport';
import { useShareIntake } from '@/features/upload/useShareIntake';
import { watchConnection } from '@/lib/connection';
import { refetchOnForeground } from '@/lib/foreground';
import { keepPdfCacheClear } from '@/lib/pdfCache';
import { createQueryClient } from '@/lib/queryClient';
import { SCREEN_OPTIONS } from '@/ui/screenOptions';

export { AppError as ErrorBoundary };

// The splash stays until the app knows which screen to open (Geist is embedded at build time, so
// nothing else has to load); then the opening film takes over from it (LaunchFilm).
void SplashScreen.preventAutoHideAsync();

export default function RootLayout() {
  const [queryClient] = useState(createQueryClient);
  useShareIntake();
  useEffect(watchConnection, []);
  useEffect(keepPdfCacheClear, []);
  useEffect(keepExportsClear, []);
  useEffect(refetchOnForeground, []);
  return (
    <QueryClientProvider client={queryClient}>
      <AuthGateProvider>
        <StatusBar style="light" />
        <RootNavigator />
      </AuthGateProvider>
    </QueryClientProvider>
  );
}

/** The route each phase opens on. `starting` never shows: the splash is still up. */
const HOME = {
  starting: '(onboarding)',
  signedOut: '(onboarding)',
  finishing: '(onboarding)',
  checking: '(onboarding)',
  sending: 'review-consent',
  consent: 'review-consent',
  consentFailed: 'review-consent',
  ready: '(main)',
  update: 'update-required',
} as const satisfies Record<GatePhase, string>;

/** The screen a code is typed on. Whoever was signed in when they asked for theirs logs in again. */
const CODE_SCREEN = {
  signup: '/sign-up',
  login: '/log-in',
  reset: '/forgot-password',
  change: '/log-in',
  confirm: '/log-in',
} as const satisfies Record<SentCode['for'], string>;

/**
 * Which routes exist follows the auth gate, so no screen decides by itself where to go. A guard
 * that closes takes its screens off the stack and puts the phase's own route in their place.
 */
function RootNavigator() {
  const { phase, mainOpen, sessionEnded, sentCode } = useAuthGate();
  const [started, setStarted] = useState(false);
  if (!started && phase !== 'starting' && phase !== 'checking') setStarted(true);

  const reviewing = HOME[phase] === 'review-consent';
  // Over the app's own screens the consent is opened on top, so they are still there after it.
  useEffect(() => {
    if (reviewing && mainOpen) router.navigate('/review-consent');
  }, [reviewing, mainOpen]);
  // No welcome for whoever was signed in, or left the app to read the code in their email.
  const goOn = sessionEnded
    ? '/log-in'
    : phase === 'signedOut' && sentCode !== null
      ? CODE_SCREEN[sentCode.for]
      : null;
  useEffect(() => {
    if (goOn !== null) router.navigate(goOn);
  }, [goOn]);

  const home = { name: HOME[phase] };
  return (
    <LaunchFilm ready={started}>
      {started && (
        <Stack screenOptions={SCREEN_OPTIONS}>
          <Stack.Protected guard={mainOpen} redirectTo={home}>
            <Stack.Screen name="(main)" />
          </Stack.Protected>
          {/* Also while a new sign-in is being checked: its screen shows that it is busy. */}
          <Stack.Protected guard={HOME[phase] === '(onboarding)'} redirectTo={home}>
            <Stack.Screen name="(onboarding)" />
          </Stack.Protected>
          {/* Accepted over the app's own screens, it only goes away. */}
          <Stack.Protected guard={reviewing} redirectTo={mainOpen ? undefined : home}>
            <Stack.Screen name="review-consent" options={{ gestureEnabled: false }} />
          </Stack.Protected>
          <Stack.Protected guard={phase === 'update'} redirectTo={home}>
            <Stack.Screen name="update-required" />
          </Stack.Protected>
          {/* Always: whoever may read nothing else can still read what we keep of theirs. */}
          <Stack.Screen name="notice" />
        </Stack>
      )}
    </LaunchFilm>
  );
}
