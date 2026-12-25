import { focusManager, QueryObserver } from '@tanstack/react-query';
import { act, renderHook } from '@testing-library/react-native';

import { onForeground, refetchOnForeground, useNow } from './foreground';
import { createQueryClient } from './queryClient';
import { mockAppState } from './testing/appState';

afterEach(() => jest.restoreAllMocks());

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
