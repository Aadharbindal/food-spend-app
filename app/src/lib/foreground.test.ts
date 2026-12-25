import { focusManager, QueryObserver } from '@tanstack/react-query';
import { act, renderHook } from '@testing-library/react-native';
import { AppState } from 'react-native';

import { onForeground, refetchOnForeground, untilForeground, useNow } from './foreground';
import { createQueryClient } from './queryClient';
import { mockAppState } from './testing/appState';

afterEach(() => {
  jest.useRealTimers();
  jest.restoreAllMocks();
});

it('onForeground runs on every return, until stopped', () => {
  const app = mockAppState();
  const listener = jest.fn();
  const stop = onForeground(listener);
  app.change('background');
  expect(listener).not.toHaveBeenCalled();
  app.change('active');
  expect(listener).toHaveBeenCalledTimes(1);
  stop();
  app.change('active');
  expect(listener).toHaveBeenCalledTimes(1);
});

it('untilForeground waits for the user to come back, and not at all when they are here', async () => {
  const app = mockAppState();
  AppState.currentState = 'active';
  await untilForeground();

  AppState.currentState = 'background';
  const back = jest.fn();
  const waiting = untilForeground().then(back);
  await Promise.resolve();
  expect(back).not.toHaveBeenCalled();
  AppState.currentState = 'active';
  app.change('active');
  await waiting;
  expect(app.listeners.size).toBe(0);
});

it('refetchOnForeground reads what is on screen again on return', async () => {
  const app = mockAppState();
  const stop = refetchOnForeground();
  const client = createQueryClient();
  client.mount(); // As its provider does.
  const read = jest.fn(() => Promise.resolve(1));
  const observer = new QueryObserver(client, { queryKey: ['orders'], queryFn: read });
  const leave = observer.subscribe(() => undefined);
  await observer.refetch();
  read.mockClear();

  app.change('background');
  expect(focusManager.isFocused()).toBe(false);
  expect(read).not.toHaveBeenCalled();
  app.change('active');
  await new Promise((next) => setTimeout(next, 0));
  expect(read).toHaveBeenCalledTimes(1);

  leave();
  client.unmount();
  client.clear();
  stop();
  expect(app.listeners.size).toBe(0);
});

it('useNow moves on when the user comes back', async () => {
  const app = mockAppState();
  const clock = jest.spyOn(Date, 'now').mockReturnValue(1000);
  const { result, unmount } = await renderHook(() => useNow());
  clock.mockReturnValue(2000);
  expect(result.current).toBe(1000);
  await act(async () => app.change('active'));
  expect(result.current).toBe(2000);
  await unmount();
  expect(app.listeners.size).toBe(0);
});

it('useNow takes the new day at midnight in India, with the app in the foreground only', async () => {
  const app = mockAppState();
  const at = (iso: string) => Date.parse(iso);
  jest.useFakeTimers({ now: at('2026-12-31T18:00:00Z') }); // 11:30 PM in India
  const pass = (minutes: number) => act(async () => jest.advanceTimersByTime(minutes * 60_000));
  const { result, unmount } = await renderHook(() => useNow());
  await pass(29);
  expect(result.current).toBe(at('2026-12-31T18:00:00Z'));
  await pass(1);
  expect(result.current).toBe(at('2026-12-31T18:30:00Z'));
  // And the next one.
  await pass(24 * 60);
  expect(result.current).toBe(at('2027-01-01T18:30:00Z'));

  await act(async () => app.change('background'));
  await pass(48 * 60);
  expect(result.current).toBe(at('2027-01-01T18:30:00Z'));
  await act(async () => app.change('active'));
  expect(result.current).toBe(at('2027-01-03T18:30:00Z'));
  await pass(24 * 60);
  expect(result.current).toBe(at('2027-01-04T18:30:00Z'));
  await unmount();
});
