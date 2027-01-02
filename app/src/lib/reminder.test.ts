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
  SchedulableTriggerInputTypes: { DATE: 'date' },
  setNotificationChannelAsync: jest.fn(() => Promise.resolve(null)),
  getPermissionsAsync: jest.fn(),
  requestPermissionsAsync: jest.fn(),
  scheduleNotificationAsync: jest.fn(() => Promise.resolve('weekly-reminder')),
  cancelScheduledNotificationAsync: jest.fn(() => Promise.resolve()),
}));
const { getPermissionsAsync, requestPermissionsAsync } = jest.mocked(Notifications);
const schedule = jest.mocked(Notifications.scheduleNotificationAsync);
const cancel = jest.mocked(Notifications.cancelScheduledNotificationAsync);
const SUNDAY = { weekday: 0, hour: 19, minute: 0 };

beforeEach(() => jest.clearAllMocks());

const notice = (title: string) => ({ at: new Date(2026, 11, 20, 19), title, body: 'B' });

it('sets each notification at its time, in place of the ones before', async () => {
  await keepReminder([notice('first'), notice('second')]);
  expect(cancel).toHaveBeenCalledWith('weekly-reminder');
  expect(schedule.mock.calls.map(([{ content }]) => content.title)).toEqual(['first', 'second']);
  const [{ identifier, trigger }] = schedule.mock.calls[0] ?? [{} as never];
  expect(trigger).toMatchObject({ type: 'date', date: new Date(2026, 11, 20, 19) });
  cancel.mockClear();
  await stopReminder();
  expect(cancel).toHaveBeenCalledWith(identifier);
});

it('sets nothing when there is none, and leaves the app alone if it cannot', async () => {
  cancel.mockRejectedValueOnce(new Error('no'));
  await expect(stopReminder()).resolves.toBeUndefined();
  expect(schedule).not.toHaveBeenCalled();
  schedule.mockRejectedValueOnce(new Error('no'));
  await expect(keepReminder([notice('first')])).resolves.toBeUndefined();
});

it('leaves none behind when it is stopped while they are being set', async () => {
  const standing = new Set<string>();
  schedule.mockImplementation(async ({ identifier = '' }) => {
    standing.add(identifier);
    return identifier;
  });
  cancel.mockImplementation(async (identifier) => void standing.delete(identifier));
  void keepReminder([notice('first'), notice('second')]);
  await stopReminder();
  expect(standing.size).toBe(0);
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
  expect(isReminder(of('weekly-reminder-3'))).toBe(true);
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
