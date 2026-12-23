import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';

import { tokens } from '@/ui/tokens';

/** Root navigator. Geist is embedded at build time (app.config.ts), so nothing loads here. */
export default function RootLayout() {
  return (
    <>
      <StatusBar style="light" />
      <Stack
        screenOptions={{
          headerShown: false,
          contentStyle: { backgroundColor: tokens.color.ink },
        }}
      />
    </>
  );
}
