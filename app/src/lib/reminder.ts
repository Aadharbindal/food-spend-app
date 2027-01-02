/**
 * The weekly notification about the user's week: this phone makes it by itself, nobody sends it.
 * What it says is in `weekNotices`.
 */
import {
  AndroidImportance,
  cancelScheduledNotificationAsync,
  getPermissionsAsync,
  requestPermissionsAsync,
  SchedulableTriggerInputTypes,
  scheduleNotificationAsync,
  setNotificationChannelAsync,
  type NotificationResponse,
} from 'expo-notifications';

import type { ReminderTime } from './phoneSettings';
import { WEEKS_AHEAD, type WeekNotice } from './weekNotices';

const REMINDER = 'weekly-reminder';

const DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

/** How many times of the day there are to pick from: one each half hour. */
export const TIMES = 48;
export const timeAt = (index: number): Pick<ReminderTime, 'hour' | 'minute'> => ({
  hour: Math.floor(index / 2),
  minute: (index % 2) * 30,
});

export const mayNotify = async (): Promise<boolean> => (await getPermissionsAsync()).granted;

/** Android asks the user once or twice; after that only its own settings change the answer. */
export async function askToNotify(): Promise<boolean> {
  // Android 13 asks nobody before the app has a channel.
  await makeChannel();
  return (await requestPermissionsAsync()).granted;
}

const makeChannel = () =>
  setNotificationChannelAsync(REMINDER, {
    name: 'Your week',
    importance: AndroidImportance.DEFAULT,
  });

/** One thing at a time: a text must not be set after the reminder was stopped. */
let last: Promise<void> = Promise.resolve();
const inTurn = (work: () => Promise<void>): Promise<void> => (last = last.then(work, work));

/** Has these notifications come, in place of the ones before. A failure is made up for later. */
export const keepReminder = (notices: readonly WeekNotice[]): Promise<void> =>
  inTurn(async () => {
    await cancelAll();
    if (notices.length === 0) return;
    try {
      await makeChannel();
      for (const [index, { at, title, body }] of notices.entries()) {
        await scheduleNotificationAsync({
          identifier: `${REMINDER}-${index}`,
          content: { title, body },
          trigger: {
            type: SchedulableTriggerInputTypes.DATE,
            channelId: REMINDER,
            date: at,
          },
        });
      }
    } catch {
      // The app sets them again every time it opens.
    }
  });

export const stopReminder = (): Promise<void> => keepReminder([]);

/** `REMINDER` by itself is the one that versions before 0.4 set. */
const ALL = [
  REMINDER,
  ...Array.from({ length: WEEKS_AHEAD }, (_, index) => `${REMINDER}-${index}`),
];

async function cancelAll(): Promise<void> {
  await Promise.allSettled(ALL.map((identifier) => cancelScheduledNotificationAsync(identifier)));
}

/** Whether this is a tap on the reminder. */
export const isReminder = (response: NotificationResponse | null | undefined): boolean =>
  response?.notification.request.identifier.startsWith(REMINDER) ?? false;

/** `7 PM`, `12:30 AM` */
export function timeText({ hour, minute }: Pick<ReminderTime, 'hour' | 'minute'>): string {
  const minutes = minute === 0 ? '' : `:${String(minute).padStart(2, '0')}`;
  return `${hour % 12 || 12}${minutes} ${hour < 12 ? 'AM' : 'PM'}`;
}

export const dayName = (weekday: number): string => DAYS[weekday] ?? '';

/** `Sunday at 7 PM` */
export const reminderText = (time: ReminderTime): string =>
  `${dayName(time.weekday)} at ${timeText(time)}`;
