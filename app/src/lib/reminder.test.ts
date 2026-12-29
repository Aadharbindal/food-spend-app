import * as Notifications from 'expo-notifications';

import {
  askToNotify,
  isReminder,
  keepReminder,
  mayNotify,
  reminderText,
  stopReminder,
  TIMES,
  timeAt,
  timeText,
} from './reminder';

jest.mock('expo-notifications', () => ({
  AndroidImportance: { DEFAULT: 5 },
  SchedulableTriggerInputTypes: { WEEKLY: 'weekly' },
  setNotificationChannelAsync: jest.fn(() => Promise.resolve(null)),
  getPermissionsAsync: jest.fn(),
  requestPermissionsAsync: jest.fn(),
  scheduleNotificationAsync: jest.fn(() => Promise.resolve('weekly-reminder')),
  cancelScheduledNotificationAsync: jest.fn(() => Promise.resolve()),
}));
const { getPermissionsAsync, requestPermissionsAsync, scheduleNotificationAsync } =
  jest.mocked(Notifications);
const cancel = jest.mocked(Notifications.cancelScheduledNotificationAsync);
const SUNDAY = { weekday: 0, hour: 19, minute: 0 };

beforeEach(() => jest.clearAllMocks());

it('comes every week at the time picked, and says nothing about orders', async () => {
  await keepReminder({ weekday: 6, hour: 9, minute: 30 });
  expect(scheduleNotificationAsync).toHaveBeenCalledTimes(1);
  const [{ identifier, content, trigger }] = scheduleNotificationAsync.mock.calls[0] ?? [
    {} as never,
  ];
  // Android counts the days from 1, Sunday first.
  expect(trigger).toMatchObject({ type: 'weekly', weekday: 7, hour: 9, minute: 30 });
  expect(content).toEqual({ title: 'Add this week’s invoices', body: expect.any(String) });
  await stopReminder();
  expect(cancel).toHaveBeenCalledWith(identifier);
});

it('stops when there is none, and leaves the app alone if it cannot', async () => {
  await keepReminder(null);
  expect(scheduleNotificationAsync).not.toHaveBeenCalled();
  expect(cancel).toHaveBeenCalledTimes(1);
  cancel.mockRejectedValueOnce(new Error('no'));
  await expect(stopReminder()).resolves.toBeUndefined();
  scheduleNotificationAsync.mockRejectedValueOnce(new Error('no'));
  await expect(keepReminder(SUNDAY)).resolves.toBeUndefined();
});

it('asks Android whether it may notify', async () => {
  getPermissionsAsync.mockResolvedValue({ granted: false } as never);
  await expect(mayNotify()).resolves.toBe(false);
  requestPermissionsAsync.mockResolvedValue({ granted: true } as never);
  await expect(askToNotify()).resolves.toBe(true);
});

it('knows its own notification from any other', () => {
  const of = (identifier: string) => ({ notification: { request: { identifier } } }) as never;
  expect(isReminder(of('weekly-reminder'))).toBe(true);
  expect(isReminder(of('other'))).toBe(false);
  expect(isReminder(null)).toBe(false);
  expect(isReminder(undefined)).toBe(false);
});

it('writes the time, and has one for each half hour of a day', () => {
  expect(reminderText(SUNDAY)).toBe('Sunday at 7 PM');
  expect(reminderText({ weekday: 3, hour: 0, minute: 30 })).toBe('Wednesday at 12:30 AM');
  expect(timeText({ hour: 12, minute: 0 })).toBe('12 PM');
  expect(TIMES).toBe(48);
  expect(timeAt(47)).toEqual({ hour: 23, minute: 30 });
});
