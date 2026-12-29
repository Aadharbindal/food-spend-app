import type { ExpoConfig } from 'expo/config';
import { AndroidConfig, type ExportedConfig } from 'expo/config-plugins';

import appConfig, { setSingleTaskLaunchMode, versionCodeOf } from './app.config';
import { version } from './package.json';
import { tokens } from './src/ui/tokens';

// The app has no Node types, and its code must not use Node: what this test needs is named here.
const { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync } = jest.requireActual<{
  mkdirSync: (path: string) => void;
  mkdtempSync: (prefix: string) => string;
  readdirSync: (path: string) => string[];
  readFileSync: (path: string, encoding: 'utf8') => string;
  rmSync: (path: string, options: { recursive: boolean }) => void;
}>('node:fs');
const { tmpdir } = jest.requireActual<{ tmpdir: () => string }>('node:os');
const { join } = jest.requireActual<{ join: (...parts: string[]) => string }>('node:path');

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

/** What our own steps of a prebuild make: `<application>`'s attributes and the XML files. */
async function prebuild({ mods }: ExportedConfig) {
  const projectRoot = mkdtempSync(join(tmpdir(), 'spendish-prebuild-'));
  try {
    mkdirSync(join(projectRoot, 'android'));
    const modRequest = { projectRoot };
    const manifest = templateManifest();
    await mods?.android?.manifest?.({ modRequest, modResults: manifest } as never);
    await mods?.android?.dangerous?.({ modRequest, modResults: {} } as never);
    const folder = join(projectRoot, 'android/app/src/main/res/xml');
    const files = readdirSync(folder).map((name): [string, string] => [
      name,
      readFileSync(join(folder, name), 'utf8').replace(/>\s+</g, '><'),
    ]);
    return {
      attributes: AndroidConfig.Manifest.getMainApplicationOrThrow(manifest).$,
      files: Object.fromEntries(files),
    };
  } finally {
    rmSync(projectRoot, { recursive: true });
  }
}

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
    expect(config.android?.package).toBe('app.spendish.dev');
    expect(config.scheme).toBe('spendish');
    expect(config.runtimeVersion).toEqual({ policy: 'fingerprint' });
    expect(config.userInterfaceStyle).toBe('dark');
  });

  it('ships the package.json version, the one X-App-Version sends', () => {
    expect(config.version).toBe(version);
    expect(config.android?.versionCode).toBe(versionCodeOf(version));
  });

  it('gives a later version a higher code, which Android needs for an update', () => {
    const versions = ['0.1.0', '0.1.1', '0.1.10', '0.2.0', '0.999.999', '1.0.0', '1.2.3'];
    const codes = versions.map(versionCodeOf);
    expect(codes).toEqual([...codes].sort((a, b) => a - b));
    expect(new Set(codes).size).toBe(versions.length);
    expect(codes.at(-1)).toBe(1_002_003);
  });

  it.each(['1.2', '1.2.3.4', '1.2.1000', '1.2.x', '1.2.3-beta'])(
    'refuses %s, which has no code',
    (bad) => {
      expect(() => versionCodeOf(bad)).toThrow('three numbers');
    },
  );

  it('uses the token colour and font family it cannot import', () => {
    expect(config.backgroundColor).toBe(tokens.color.ink);
    expect(config.android?.adaptiveIcon?.backgroundColor).toBe(tokens.color.ink);
    expect(pluginOptions('expo-splash-screen').backgroundColor).toBe(tokens.color.ink);
    expect(pluginOptions('expo-notifications').color).toBe(tokens.color.emerald);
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

  it('shows the splash screen in the size the opening film begins with', () => {
    expect(pluginOptions('expo-splash-screen').imageWidth).toBe(tokens.size.launch.from);
  });

  it('does not ask for what its libraries would add and it has no use for', () => {
    expect(config.android?.blockedPermissions).toEqual([
      'android.permission.ACCESS_WIFI_STATE',
      'android.permission.READ_EXTERNAL_STORAGE',
      'android.permission.READ_MEDIA_IMAGES',
      'com.google.android.c2dm.permission.RECEIVE',
    ]);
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

  it('leaves everything out of the backup and of the move to a new phone', async () => {
    const { attributes, files } = await prebuild(config);
    expect(attributes['android:dataExtractionRules']).toBe('@xml/data_extraction_rules');
    const nothing = [
      ...['root', 'file', 'database', 'sharedpref', 'external'],
      ...['device_root', 'device_file', 'device_database', 'device_sharedpref'],
    ]
      .map((domain) => `<exclude domain="${domain}" path="."/>`)
      .join('');
    expect(files['data_extraction_rules.xml']).toContain(
      `<data-extraction-rules><cloud-backup>${nothing}</cloud-backup>` +
        `<device-transfer>${nothing}</device-transfer></data-extraction-rules>`,
    );
    // It would put rules of its own in their place.
    expect(pluginOptions('expo-secure-store')).toEqual({ configureAndroidBackup: false });
  });
});

/** The config with a build flag set, for one describe block; the flag is put back after each test. */
function withFlag(flagName: 'SPENDISH_MEASURE_BUILD' | 'SPENDISH_RELEASE_BUILD') {
  // The rule is about code in the app, where Metro fills in the values. This runs in Node.
  // eslint-disable-next-line expo/no-dynamic-env-var
  const before = process.env[flagName];
  const set = (flag: string | undefined) => {
    if (flag === undefined) delete process.env[flagName];
    else process.env[flagName] = flag;
  };
  afterEach(() => set(before));
  return (flag: string | undefined): ExportedConfig => {
    set(flag);
    return buildConfig();
  };
}

describe('the released app', () => {
  const configWith = withFlag('SPENDISH_RELEASE_BUILD');
  const measuring = withFlag('SPENDISH_MEASURE_BUILD');

  it('is app.spendish, and differs from a development build in nothing else', () => {
    const normal = configWith(undefined);
    const released = configWith('1');
    expect({ ...released, mods: undefined }).toEqual({
      ...normal,
      mods: undefined,
      android: { ...normal.android, package: 'app.spendish' },
    });
  });

  it('allows no plain http', async () => {
    const { attributes, files } = await prebuild(configWith('1'));
    expect(attributes['android:networkSecurityConfig']).toBeUndefined();
    expect(Object.keys(files)).toEqual(['data_extraction_rules.xml']);
  });

  it.each(['', '0', 'true'])('is not built when the flag is %p', (flag) => {
    expect(configWith(flag).android?.package).toBe('app.spendish.dev');
  });

  it('is never a measuring build', () => {
    configWith('1');
    expect(() => measuring('1')).toThrow('not both');
  });
});

describe('the measuring build', () => {
  const configWith = withFlag('SPENDISH_MEASURE_BUILD');

  it.each([undefined, '', '0', 'true'])('is off when the flag is %p', async (flag) => {
    const normal = configWith(flag);
    expect(normal.name).toBe('Spendish');
    expect(normal.android?.package).toBe('app.spendish.dev');
    const { attributes, files } = await prebuild(normal);
    expect(attributes['android:networkSecurityConfig']).toBeUndefined();
    expect(Object.keys(files)).toEqual(['data_extraction_rules.xml']);
  });

  it('has its own package and name, and differs in nothing else', () => {
    const normal = configWith(undefined);
    const measuring = configWith('1');
    expect({ ...measuring, mods: undefined }).toEqual({
      ...normal,
      mods: undefined,
      name: 'Spendish Measure',
      android: { ...normal.android, package: 'app.spendish.dev.measure' },
    });
  });

  it('allows http to the phone itself and to nothing else', async () => {
    const { attributes, files } = await prebuild(configWith('1'));
    expect(attributes['android:networkSecurityConfig']).toBe('@xml/network_security_config');
    expect(attributes['android:usesCleartextTraffic']).toBeUndefined();
    expect(attributes['android:dataExtractionRules']).toBe('@xml/data_extraction_rules');
    expect(files['network_security_config.xml']).toContain(
      '<network-security-config><base-config cleartextTrafficPermitted="false"/>' +
        '<domain-config cleartextTrafficPermitted="true">' +
        '<domain includeSubdomains="false">127.0.0.1</domain>' +
        '<domain includeSubdomains="false">localhost</domain>' +
        '</domain-config></network-security-config>',
    );
  });
});
