/**
 * The weekly reminder to add invoices: a notification this phone makes by itself. Nobody sends it,
 * and it says nothing about what was ordered, as it may show on a locked screen.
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

/** One reminder: a new time replaces the last one. */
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
    name: 'Weekly reminder',
    importance: AndroidImportance.DEFAULT,
  });

/** Has the reminder come at this time, or with null not at all. A failure is made up for later. */
export async function keepReminder(time: ReminderTime | null): Promise<void> {
  if (time === null) return stopReminder();
  try {
    await makeChannel();
    await scheduleNotificationAsync({
      identifier: REMINDER,
      content: {
        title: 'Add this week’s invoices',
        body: 'A minute now keeps your numbers up to date.',
      },
      trigger: {
        type: SchedulableTriggerInputTypes.WEEKLY,
        channelId: REMINDER,
        weekday: time.weekday + 1,
        hour: time.hour,
        minute: time.minute,
      },
    });
  } catch {
    // The app sets it again every time it opens.
  }
}

export async function stopReminder(): Promise<void> {
  await cancelScheduledNotificationAsync(REMINDER).catch(() => undefined);
}

/** Whether this is a tap on the reminder. */
export const isReminder = (response: NotificationResponse | null | undefined): boolean =>
  response?.notification.request.identifier === REMINDER;

/** `7 PM`, `12:30 AM` */
export function timeText({ hour, minute }: Pick<ReminderTime, 'hour' | 'minute'>): string {
  const minutes = minute === 0 ? '' : `:${String(minute).padStart(2, '0')}`;
  return `${hour % 12 || 12}${minutes} ${hour < 12 ? 'AM' : 'PM'}`;
}

export const dayName = (weekday: number): string => DAYS[weekday] ?? '';

/** `Sunday at 7 PM` */
export const reminderText = (time: ReminderTime): string =>
  `${dayName(time.weekday)} at ${timeText(time)}`;
