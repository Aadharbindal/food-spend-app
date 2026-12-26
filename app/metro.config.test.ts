/** Metro's own code is plain Node; only the setting that bundles the packed frames is ours. */
jest.mock('expo/metro-config', () => ({
  getDefaultConfig: () => ({ resolver: { assetExts: ['png'], sourceExts: ['ts'] } }),
}));

it('bundles .frames files as assets, on top of what Expo bundles', () => {
  const config = jest.requireActual<{ resolver: { assetExts: string[] } }>('./metro.config');
  expect(config.resolver.assetExts).toEqual(['png', 'frames']);
});
