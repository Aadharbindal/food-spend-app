import type { ExpoConfig } from 'expo/config';
import { AndroidConfig, type ExportedConfig, XML } from 'expo/config-plugins';

import appConfig, {
  LOCAL_HTTP_ONLY,
  setNetworkSecurityConfig,
  setSingleTaskLaunchMode,
} from './app.config';
import { version } from './package.json';
import { tokens } from './src/ui/tokens';

const buildConfig = (): ExpoConfig => appConfig({ config: {} } as Parameters<typeof appConfig>[0]);
const config = buildConfig();

/** The manifest prebuild starts from, as far as our changes to it go. */
const templateManifest = (): AndroidConfig.Manifest.AndroidManifest => ({
  manifest: {
    $: { 'xmlns:android': 'http://schemas.android.com/apk/res/android' },
    queries: [],
    application: [
      {
        $: { 'android:name': '.MainApplication' },
        activity: [
          {
            $: { 'android:name': '.MainActivity', 'android:launchMode': 'standard' },
            'intent-filter': [
              {
                action: [{ $: { 'android:name': 'android.intent.action.MAIN' } }],
                category: [{ $: { 'android:name': 'android.intent.category.LAUNCHER' } }],
              },
            ],
          },
        ],
      },
    ],
  },
});

type PluginEntry = NonNullable<ExpoConfig['plugins']>[number];
function pluginOptions(name: string): Record<string, unknown> {
  const entry = config.plugins?.find(
    (plugin: PluginEntry) => Array.isArray(plugin) && plugin[0] === name,
  );
  if (!Array.isArray(entry)) throw new Error(`plugin ${name} has no options`);
  return entry[1] as Record<string, unknown>;
}

describe('app.config', () => {
  it('keeps the Android settings the foundation spec requires', () => {
    expect(config.android?.allowBackup).toBe(false);
    expect(config.android?.package).toBe('app.thaali.dev');
    expect(config.scheme).toBe('thaali');
    expect(config.runtimeVersion).toEqual({ policy: 'fingerprint' });
    expect(config.userInterfaceStyle).toBe('dark');
  });

  it('ships the package.json version, the one X-App-Version sends', () => {
    expect(config.version).toBe(version);
  });

  it('uses the token colour and font family it cannot import', () => {
    expect(config.backgroundColor).toBe(tokens.color.ink);
    expect(config.android?.adaptiveIcon?.backgroundColor).toBe(tokens.color.ink);
    expect(pluginOptions('expo-splash-screen').backgroundColor).toBe(tokens.color.ink);
    expect(pluginOptions('expo-font')).toEqual({
      android: {
        fonts: [
          {
            fontFamily: tokens.font.family,
            fontDefinitions: [400, 500, 600, 700, 800].map((weight) => ({
              path: expect.stringMatching(/^\.\/assets\/fonts\/Geist-\w+\.ttf$/),
              weight,
            })),
          },
        ],
      },
    });
  });

  it('does not ask for the Wi-Fi state, which NetInfo would add', () => {
    expect(config.android?.blockedPermissions).toEqual(['android.permission.ACCESS_WIFI_STATE']);
  });

  it('receives shared PDFs, one or many, and nothing else', () => {
    const types = ['application/pdf', 'application/octet-stream'];
    expect(pluginOptions('expo-sharing')).toEqual({
      android: { enabled: true, singleShareMimeTypes: types, multipleShareMimeTypes: types },
    });
  });

  it('pins the main activity to singleTask', () => {
    const activity = AndroidConfig.Manifest.getMainActivityOrThrow(
      setSingleTaskLaunchMode(templateManifest()),
    );
    expect(activity.$['android:launchMode']).toBe('singleTask');
    // The config itself carries the change: prebuild runs it on the real manifest.
    expect((config as ExportedConfig).mods?.android?.manifest).toEqual(expect.any(Function));
  });
});

describe('the measuring build', () => {
  const before = process.env.THAALI_MEASURE_BUILD;
  const configWith = (flag: string | undefined): ExportedConfig => {
    if (flag === undefined) delete process.env.THAALI_MEASURE_BUILD;
    else process.env.THAALI_MEASURE_BUILD = flag;
    return buildConfig();
  };
  afterEach(() => {
    configWith(before);
  });

  it.each([undefined, '', '0', 'true'])('is off when the flag is %p', (flag) => {
    const { name, android, mods } = configWith(flag);
    expect(name).toBe('Thaali');
    expect(android?.package).toBe('app.thaali.dev');
    // The step that writes the file which allows http.
    expect(mods?.android?.dangerous).toBeUndefined();
  });

  it('has its own package and name, and differs in nothing else', () => {
    const normal = configWith(undefined);
    const measuring = configWith('1');
    expect({ ...measuring, mods: undefined }).toEqual({
      ...normal,
      mods: undefined,
      name: 'Thaali Measure',
      android: { ...normal.android, package: 'app.thaali.dev.measure' },
    });
    expect(measuring.mods?.android?.dangerous).toEqual(expect.any(Function));
  });

  it('allows http to the phone itself and to nothing else', () => {
    const application = AndroidConfig.Manifest.getMainApplicationOrThrow(
      setNetworkSecurityConfig(templateManifest()),
    );
    expect(application.$['android:networkSecurityConfig']).toBe('@xml/network_security_config');
    expect(application.$['android:usesCleartextTraffic']).toBeUndefined();

    const xml = XML.format(LOCAL_HTTP_ONLY).replace(/>\s+</g, '><');
    expect(xml).toContain(
      '<network-security-config><base-config cleartextTrafficPermitted="false"/>' +
        '<domain-config cleartextTrafficPermitted="true">' +
        '<domain includeSubdomains="false">127.0.0.1</domain>' +
        '<domain includeSubdomains="false">localhost</domain>' +
        '</domain-config></network-security-config>',
    );
  });
});
