import { redirectSystemPath } from '@/app/+native-intent';
import { expectNewShare, takeShare } from '@/lib/shareIntake';

jest.mock('@/lib/shareIntake', () => ({
  isShareLink: (link: string) => link === 'spendish://expo-sharing',
  expectNewShare: jest.fn(),
  takeShare: jest.fn(() => Promise.resolve()),
}));

beforeEach(() => jest.clearAllMocks());

it('a share that starts the app opens its first screen', () => {
  expect(redirectSystemPath({ path: 'spendish://expo-sharing', initial: true })).toBe('/');
  // It may be an old one, so nothing vouches for it. The root layout takes it.
  expect(expectNewShare).not.toHaveBeenCalled();
});

it('a share to the running app is taken as new, on whatever screen is open', () => {
  expect(redirectSystemPath({ path: 'spendish://expo-sharing', initial: false })).toBeNull();
  expect(expectNewShare).toHaveBeenCalledTimes(1);
  expect(takeShare).toHaveBeenCalledTimes(1);
});

it('leaves other links alone', () => {
  expect(redirectSystemPath({ path: '/order/1', initial: false })).toBe('/order/1');
});
