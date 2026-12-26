import { config, parseConfig } from './config';

const VALID_ENV = {
  EXPO_PUBLIC_SUPABASE_URL: 'http://10.0.2.2:54321',
  EXPO_PUBLIC_SUPABASE_ANON_KEY: 'sb_publishable_test',
  EXPO_PUBLIC_API_URL: 'http://10.0.2.2:8000/',
};

describe('parseConfig', () => {
  it('reads the public settings and the app version', () => {
    expect(parseConfig(VALID_ENV, '0.1.0')).toEqual({
      supabaseUrl: 'http://10.0.2.2:54321',
      supabaseAnonKey: 'sb_publishable_test',
      apiUrl: 'http://10.0.2.2:8000',
      appVersion: '0.1.0',
    });
  });

  it('drops trailing slashes from the URLs so paths join cleanly', () => {
    const config = parseConfig(
      { ...VALID_ENV, EXPO_PUBLIC_SUPABASE_URL: 'https://example.supabase.co//' },
      '1.2.3',
    );
    expect(config.supabaseUrl).toBe('https://example.supabase.co');
  });

  it('takes a Google web client id, and treats an empty one as not set', () => {
    const id = '123-abc.apps.googleusercontent.com';
    const parse = (value: string) =>
      parseConfig({ ...VALID_ENV, EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID: value }, '0.1.0');
    expect(parse(id).googleWebClientId).toBe(id);
    expect(parse('')).not.toHaveProperty('googleWebClientId');
    expect(() => parse('my-client')).toThrow(/EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID/);
  });

  it.each([
    ['a missing Supabase URL', { ...VALID_ENV, EXPO_PUBLIC_SUPABASE_URL: undefined }],
    ['a Supabase URL that is not http(s)', { ...VALID_ENV, EXPO_PUBLIC_SUPABASE_URL: 'ftp://x' }],
    ['an empty anon key', { ...VALID_ENV, EXPO_PUBLIC_SUPABASE_ANON_KEY: '' }],
    ['a malformed API URL', { ...VALID_ENV, EXPO_PUBLIC_API_URL: 'not a url' }],
  ])('refuses %s, naming only the setting', (_label, env) => {
    expect(() => parseConfig(env, '0.1.0')).toThrow(/^Invalid app configuration: EXPO_PUBLIC_/);
  });

  it.each([undefined, '', '1.2', 'v1.2.3', '1.2.3-beta'])(
    'refuses the app version %p, which the API cannot compare',
    (version) => {
      expect(() => parseConfig(VALID_ENV, version)).toThrow(
        /^Invalid app configuration: appVersion/,
      );
    },
  );

  it('never echoes a setting value in its error', () => {
    const env = { ...VALID_ENV, EXPO_PUBLIC_API_URL: 'secret-looking-value' };
    expect(() => parseConfig(env, '0.1.0')).toThrow(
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
