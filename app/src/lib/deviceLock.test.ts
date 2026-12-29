import { authenticateAsync, getEnrolledLevelAsync } from 'expo-local-authentication';

import { askForDeviceLock } from './deviceLock';

jest.mock('expo-local-authentication', () => ({
  SecurityLevel: { NONE: 0, SECRET: 1 },
  getEnrolledLevelAsync: jest.fn(),
  authenticateAsync: jest.fn(),
}));
const level = jest.mocked(getEnrolledLevelAsync);
const ask = jest.mocked(authenticateAsync);

beforeEach(() => {
  level.mockReset().mockResolvedValue(1);
  ask.mockReset().mockResolvedValue({ success: true });
});

it('lets the user in after the phone’s own check', async () => {
  await expect(askForDeviceLock('Unlock Spendish')).resolves.toBe('passed');
  expect(ask).toHaveBeenCalledWith(expect.objectContaining({ promptMessage: 'Unlock Spendish' }));
});

it('does not when it is cancelled or cannot be asked', async () => {
  ask.mockResolvedValue({ success: false, error: 'user_cancel' });
  await expect(askForDeviceLock('')).resolves.toBe('refused');
  ask.mockRejectedValue(new Error('no activity'));
  await expect(askForDeviceLock('')).resolves.toBe('refused');
});

it('says when the phone has no lock of its own', async () => {
  level.mockResolvedValue(0);
  await expect(askForDeviceLock('')).resolves.toBe('none');
  expect(ask).not.toHaveBeenCalled();
});

it('asks once at a time', async () => {
  let answer = (_: { success: true }) => undefined as void;
  ask.mockReturnValue(new Promise((resolve) => (answer = resolve)));
  const first = askForDeviceLock('');
  const second = askForDeviceLock('');
  await Promise.resolve();
  answer({ success: true });
  await expect(Promise.all([first, second])).resolves.toEqual(['passed', 'passed']);
  expect(ask).toHaveBeenCalledTimes(1);
});
