import type { ConfigContext, ExpoConfig } from 'expo/config';
import {
  AndroidConfig,
  type ConfigPlugin,
  withAndroidManifest,
  withDangerousMod,
  XML,
} from 'expo/config-plugins';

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

/** An XML file among the Android resources and the attribute of `<application>` that names it. */
type XmlResource = { attribute: `android:${string}`; name: string; content: XML.XMLObject };

const withXmlResource: ConfigPlugin<XmlResource> = (config, { attribute, name, content }) =>
  withDangerousMod(
    withAndroidManifest(config, (manifestConfig) => {
      const { getMainApplicationOrThrow } = AndroidConfig.Manifest;
      getMainApplicationOrThrow(manifestConfig.modResults).$[attribute] = `@xml/${name}`;
      return manifestConfig;
    }),
    [
      'android',
      async (modConfig) => {
        const resources = await AndroidConfig.Paths.getResourceFolderAsync(
          modConfig.modRequest.projectRoot,
        );
        await XML.writeXMLAsync({ path: `${resources}/xml/${name}.xml`, xml: content });
        return modConfig;
      },
    ],
  );

/** Every place Android can copy an app's data from. `device_` is storage open before the unlock. */
const DATA_DOMAINS = ['root', 'file', 'database', 'sharedpref', 'external'].concat(
  ['root', 'file', 'database', 'sharedpref'].map((domain) => `device_${domain}`),
);
const NO_DATA = [{ exclude: DATA_DOMAINS.map((domain) => ({ $: { domain, path: '.' } })) }];

/**
 * From Android 12 on, `allowBackup: false` stops the backup to Google, but on some phones not the
 * move to a new phone. These rules leave everything out of both.
 */
const DATA_STAYS_HERE: XmlResource = {
  attribute: 'android:dataExtractionRules',
  name: 'data_extraction_rules',
  content: { 'data-extraction-rules': { 'cloud-backup': NO_DATA, 'device-transfer': NO_DATA } },
};

/**
 * The measuring build (docs/ops/measure-release-build.md): a release build that the owner's phone
 * runs against the laptop, over `adb reverse`. Android refuses plain http in a release build, so
 * this one allows it, to the phone's own address only. It has a package of its own: it installs
 * next to the app and can never be taken for it, nor be released as it.
 */
const isMeasureBuild = () => process.env.SPENDISH_MEASURE_BUILD === '1';

/**
 * The app that testers get (docs/ops/release-runbook.md). Only the release workflow builds it.
 * Every other build has a package of its own, so none can take its place on a phone.
 */
const isReleaseBuild = () => process.env.SPENDISH_RELEASE_BUILD === '1';

/** What the build is called, and as which app Android installs it. */
function identity(): { name: string; androidPackage: string } {
  if (isMeasureBuild()) {
    if (isReleaseBuild()) throw new Error('A build is for measuring or for release, not both');
    return { name: 'Spendish Measure', androidPackage: 'app.spendish.dev.measure' };
  }
  return {
    name: 'Spendish',
    androidPackage: isReleaseBuild() ? 'app.spendish' : 'app.spendish.dev',
  };
}

const PART_LIMIT = 1000;

/** Android refuses an update with a lower number than the installed app's: `1.2.3` is 1002003. */
export function versionCodeOf(appVersion: string): number {
  const parts = appVersion.split('.').map(Number);
  if (parts.length !== 3 || !parts.every((part) => Number.isInteger(part) && part < PART_LIMIT)) {
    throw new Error(`The version must be three numbers below ${PART_LIMIT}, not ${appVersion}`);
  }
  return parts.reduce((code, part) => code * PART_LIMIT + part, 0);
}

/** Android's network security config: http to these two names, https to everything else. */
const LOCAL_HTTP_ONLY: XmlResource = {
  attribute: 'android:networkSecurityConfig',
  name: 'network_security_config',
  content: {
    'network-security-config': {
      'base-config': [{ $: { cleartextTrafficPermitted: 'false' } }],
      'domain-config': [
        {
          $: { cleartextTrafficPermitted: 'true' },
          domain: ['127.0.0.1', 'localhost'].map((host) => ({
            $: { includeSubdomains: 'false' },
            _: host,
          })),
        },
      ],
    },
  },
};

/**
 * The native config is loaded by Node before any bundling, so it cannot import src/ui/tokens.ts
 * (a TypeScript module). The three values it needs are repeated here; app.config.test.ts pins them
 * to the tokens so they cannot drift.
 */
const INK = '#0A0A0B';
const EMERALD = '#2EE59D';
const FONT_FAMILY = 'Geist';

/** Geist, embedded at build time as one Android font family with a face per weight. */
const GEIST_FACES = [
  { file: 'Geist-Regular.ttf', weight: 400 },
  { file: 'Geist-Medium.ttf', weight: 500 },
  { file: 'Geist-SemiBold.ttf', weight: 600 },
  { file: 'Geist-Bold.ttf', weight: 700 },
  { file: 'Geist-ExtraBold.ttf', weight: 800 },
] as const;

export default ({ config }: ConfigContext): ExpoConfig => {
  const { name, androidPackage } = identity();
  const base = withSingleTaskLaunchMode({
    ...config,
    // The owner chose the name on 2026-12-26; the mockups still show the old working name.
    name,
    slug: 'spendish',
    // The single app version: X-App-Version sends it and the API compares it with MIN_APP_VERSION.
    version,
    scheme: 'spendish',
    // Android first; iOS comes with the launch milestone (sub-project 7).
    platforms: ['android'],
    orientation: 'portrait',
    icon: './assets/icon.png',
    // Dark only (spec 3).
    userInterfaceStyle: 'dark',
    backgroundColor: INK,
    runtimeVersion: { policy: 'fingerprint' },
    android: {
      package: androidPackage,
      versionCode: versionCodeOf(version),
      // Invoices and the session never leave the phone through Android's backup (foundation 7.8);
      // DATA_STAYS_HERE adds the move to a new phone.
      allowBackup: false,
      blockedPermissions: [
        // NetInfo asks for it, to tell the Wi-Fi's name. The app only asks whether it is connected.
        'android.permission.ACCESS_WIFI_STATE',
        // expo-screen-capture asks for them, to notice a screenshot. The app only prevents them.
        'android.permission.READ_EXTERNAL_STORAGE',
        'android.permission.READ_MEDIA_IMAGES',
        // expo-notifications asks for it, for messages from a server. The app's reminder is made
        // on the phone, and nothing is ever sent to it.
        'com.google.android.c2dm.permission.RECEIVE',
      ],
      adaptiveIcon: {
        backgroundColor: INK,
        foregroundImage: './assets/android-icon-foreground.png',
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
          // The first frame of the opening film, in the film's size (tokens.size.launch.from).
          image: './assets/splash-icon.png',
          imageWidth: 220,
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
      // The app's own rules (DATA_STAYS_HERE) leave everything out: SecureStore writes none.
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
      // The mark in the status bar next to the weekly reminder: Android wants it white.
      ['expo-notifications', { icon: './assets/notification-icon.png', color: EMERALD }],
      'expo-build-properties',
    ],
    experiments: { typedRoutes: true },
  });
  const app = withXmlResource(base, DATA_STAYS_HERE);
  return isMeasureBuild() ? withXmlResource(app, LOCAL_HTTP_ONLY) : app;
};
