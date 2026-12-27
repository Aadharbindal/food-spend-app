import { config, parseConfig } from './config';

const VALID_ENV = {
  EXPO_PUBLIC_SUPABASE_URL: 'http://10.0.2.2:54321',
  EXPO_PUBLIC_SUPABASE_ANON_KEY: 'sb_publishable_test',
  EXPO_PUBLIC_API_URL: 'http://10.0.2.2:8000/',
};

const HTTPS_ENV = {
  ...VALID_ENV,
  EXPO_PUBLIC_SUPABASE_URL: 'https://example.supabase.co',
  EXPO_PUBLIC_API_URL: 'https://api.example.com',
};

describe('parseConfig', () => {
  it('reads the public settings and the app version', () => {
    expect(parseConfig(VALID_ENV, '0.1.0', true)).toEqual({
      supabaseUrl: 'http://10.0.2.2:54321',
      supabaseAnonKey: 'sb_publishable_test',
      apiUrl: 'http://10.0.2.2:8000',
      appVersion: '0.1.0',
    });
  });

  it('drops trailing slashes from the URLs so paths join cleanly', () => {
    const config = parseConfig(
      { ...HTTPS_ENV, EXPO_PUBLIC_SUPABASE_URL: 'https://example.supabase.co//' },
      '1.2.3',
      false,
    );
    expect(config.supabaseUrl).toBe('https://example.supabase.co');
  });

  it('takes a Google web client id, and treats an empty one as not set', () => {
    const id = '123-abc.apps.googleusercontent.com';
    const parse = (value: string) =>
      parseConfig({ ...VALID_ENV, EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID: value }, '0.1.0', true);
    expect(parse(id).googleWebClientId).toBe(id);
    expect(parse('')).not.toHaveProperty('googleWebClientId');
    expect(() => parse('my-client')).toThrow(/EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID/);
  });

  it('takes the address of new versions as it is, and treats an empty one as not set', () => {
    const parse = (value: string) =>
      parseConfig({ ...VALID_ENV, EXPO_PUBLIC_UPDATE_URL: value }, '0.1.0', true);
    const folder = 'https://files.example.com/folder?id=1&open=1';
    expect(parse(folder).updateUrl).toBe(folder);
    expect(parse('')).not.toHaveProperty('updateUrl');
    expect(() => parse('http://files.example.com')).toThrow(/EXPO_PUBLIC_UPDATE_URL/);
  });

  it.each([
    ['a missing Supabase URL', { ...VALID_ENV, EXPO_PUBLIC_SUPABASE_URL: undefined }],
    ['a Supabase URL that is not http(s)', { ...VALID_ENV, EXPO_PUBLIC_SUPABASE_URL: 'ftp://x' }],
    ['an empty anon key', { ...VALID_ENV, EXPO_PUBLIC_SUPABASE_ANON_KEY: '' }],
    ['a malformed API URL', { ...VALID_ENV, EXPO_PUBLIC_API_URL: 'not a url' }],
  ])('refuses %s, naming only the setting', (_label, env) => {
    expect(() => parseConfig(env, '0.1.0', true)).toThrow(
      /^Invalid app configuration: EXPO_PUBLIC_/,
    );
  });

  it.each(['EXPO_PUBLIC_SUPABASE_URL', 'EXPO_PUBLIC_API_URL'])(
    'refuses http for %s in a release build',
    (name) => {
      expect(() =>
        parseConfig({ ...HTTPS_ENV, [name]: 'http://10.0.2.2:1' }, '0.1.0', false),
      ).toThrow(`Invalid app configuration: ${name}`);
    },
  );

  it('takes http in development and in a release build that asks for it', () => {
    expect(parseConfig(VALID_ENV, '0.1.0', true).apiUrl).toBe('http://10.0.2.2:8000');
    const asking = { ...VALID_ENV, EXPO_PUBLIC_ALLOW_HTTP: '1' };
    expect(parseConfig(asking, '0.1.0', false).apiUrl).toBe('http://10.0.2.2:8000');
    expect(() =>
      parseConfig({ ...asking, EXPO_PUBLIC_ALLOW_HTTP: 'false' }, '0.1.0', false),
    ).toThrow(/EXPO_PUBLIC_/);
  });

  it.each([undefined, '', '1.2', 'v1.2.3', '1.2.3-beta'])(
    'refuses the app version %p, which the API cannot compare',
    (version) => {
      expect(() => parseConfig(VALID_ENV, version, true)).toThrow(
        /^Invalid app configuration: appVersion/,
      );
    },
  );

  it('never echoes a setting value in its error', () => {
    const env = { ...VALID_ENV, EXPO_PUBLIC_API_URL: 'secret-looking-value' };
    expect(() => parseConfig(env, '0.1.0', true)).toThrow(
      expect.not.objectContaining({ message: expect.stringContaining('secret-looking-value') }),
    );
  });
});

describe('config', () => {
  it('is parsed once from the environment the tests run with', () => {
    // jest.setup-env.js sets the EXPO_PUBLIC_* values; the version comes from package.json.
    expect(config.supabaseUrl).toBe('http://127.0.0.1:54321');
    expect(config.appVersion).toMatch(/^\d+\.\d+\.\d+$/);
  });
});
