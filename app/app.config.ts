import type { ConfigContext, ExpoConfig } from 'expo/config';
import { AndroidConfig, type ConfigPlugin, withAndroidManifest } from 'expo/config-plugins';

import { version } from './package.json';

/**
 * Share intents and deep links must reuse the running activity instead of stacking a second
 * copy (foundation spec 7.8), so the main activity is pinned to singleTask.
 */
export function setSingleTaskLaunchMode(
  manifest: AndroidConfig.Manifest.AndroidManifest,
): AndroidConfig.Manifest.AndroidManifest {
  const activity = AndroidConfig.Manifest.getMainActivityOrThrow(manifest);
  activity.$['android:launchMode'] = 'singleTask';
  return manifest;
}

const withSingleTaskLaunchMode: ConfigPlugin = (config) =>
  withAndroidManifest(config, (manifestConfig) => {
    manifestConfig.modResults = setSingleTaskLaunchMode(manifestConfig.modResults);
    return manifestConfig;
  });

/**
 * The native config is loaded by Node before any bundling, so it cannot import src/ui/tokens.ts
 * (a TypeScript module). The two values it needs are repeated here; app.config.test.ts pins them
 * to the tokens so they cannot drift.
 */
const INK = '#0A0A0B';
const FONT_FAMILY = 'Geist';

/** Geist, embedded at build time as one Android font family with a face per weight. */
const GEIST_FACES = [
  { file: 'Geist-Regular.ttf', weight: 400 },
  { file: 'Geist-Medium.ttf', weight: 500 },
  { file: 'Geist-SemiBold.ttf', weight: 600 },
  { file: 'Geist-Bold.ttf', weight: 700 },
  { file: 'Geist-ExtraBold.ttf', weight: 800 },
] as const;

export default ({ config }: ConfigContext): ExpoConfig =>
  withSingleTaskLaunchMode({
    ...config,
    // "Thaali" is the mockups' placeholder; the owner names the app before M4 (spec 8).
    name: 'Thaali',
    slug: 'thaali',
    // The single app version: X-App-Version sends it and the API compares it with MIN_APP_VERSION.
    version,
    scheme: 'thaali',
    // Android first; iOS comes with the launch milestone (sub-project 7).
    platforms: ['android'],
    orientation: 'portrait',
    icon: './assets/icon.png',
    // Dark only (spec 3).
    userInterfaceStyle: 'dark',
    backgroundColor: INK,
    runtimeVersion: { policy: 'fingerprint' },
    android: {
      package: 'app.thaali.dev',
      // Invoices and the session never leave the phone through Android backup (foundation 7.8).
      allowBackup: false,
      // NetInfo asks for it, to tell the Wi-Fi's name. The app only asks whether it is connected.
      blockedPermissions: ['android.permission.ACCESS_WIFI_STATE'],
      adaptiveIcon: {
        backgroundColor: INK,
        foregroundImage: './assets/android-icon-foreground.png',
        backgroundImage: './assets/android-icon-background.png',
        monochromeImage: './assets/android-icon-monochrome.png',
      },
      predictiveBackGestureEnabled: false,
    },
    plugins: [
      'expo-router',
      'expo-status-bar',
      [
        'expo-splash-screen',
        {
          image: './assets/splash-icon.png',
          imageWidth: 160,
          backgroundColor: INK,
        },
      ],
      [
        'expo-font',
        {
          android: {
            fonts: [
              {
                fontFamily: FONT_FAMILY,
                fontDefinitions: GEIST_FACES.map(({ file, weight }) => ({
                  path: `./assets/fonts/${file}`,
                  weight,
                })),
              },
            ],
          },
        },
      ],
      // allowBackup is false, so there are no backup rules for SecureStore to write.
      ['expo-secure-store', { configureAndroidBackup: false }],
      // Receives shared invoices: the intent filters of the main activity. Many apps share a PDF as
      // plain bytes, so those are let in too and looked at (src/lib/queueFiles.ts).
      [
        'expo-sharing',
        {
          android: {
            enabled: true,
            singleShareMimeTypes: ['application/pdf', 'application/octet-stream'],
            multipleShareMimeTypes: ['application/pdf', 'application/octet-stream'],
          },
        },
      ],
      'expo-build-properties',
    ],
    experiments: { typedRoutes: true },
  });
