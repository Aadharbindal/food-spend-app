import { tokens } from './tokens';

/** Every navigator's screens: no header, on the app's background. */
export const SCREEN_OPTIONS = {
  headerShown: false,
  contentStyle: { backgroundColor: tokens.color.ink },
} as const;
