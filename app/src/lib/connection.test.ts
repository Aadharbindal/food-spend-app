import { onlineManager } from '@tanstack/react-query';
import { act, renderHook } from '@testing-library/react-native';

import { useOnline, watchConnection } from './connection';

type State = { isConnected: boolean | null };
const mockNetInfo = {
  configure: jest.fn<void, [{ reachabilityShouldRun: () => boolean }]>(),
  listeners: new Set<(state: State) => void>(),
};
jest.mock('@react-native-community/netinfo', () => ({
  configure: (options: { reachabilityShouldRun: () => boolean }) => mockNetInfo.configure(options),
  addEventListener: (listener: (state: State) => void) => {
    mockNetInfo.listeners.add(listener);
    return () => mockNetInfo.listeners.delete(listener);
  },
}));

const report = (isConnected: boolean | null) =>
  act(async () => mockNetInfo.listeners.forEach((listener) => listener({ isConnected })));

let stop = () => undefined as void;
beforeEach(() => {
  mockNetInfo.configure.mockClear();
  stop = watchConnection();
});
afterEach(() => stop());

it('switches off the reachability probe, which would call a third party', () => {
  expect(mockNetInfo.configure).toHaveBeenCalledTimes(1);
  expect(mockNetInfo.configure.mock.calls[0]?.[0].reachabilityShouldRun()).toBe(false);
});

it('tells screens and queries when the connection drops and comes back', async () => {
  const { result } = await renderHook(() => useOnline());
  expect(result.current).toBe(true);
  await report(false);
  expect(result.current).toBe(false);
  expect(onlineManager.isOnline()).toBe(false);
  await report(true);
  expect(result.current).toBe(true);
});

it('counts a connection it does not know about yet as one', async () => {
  await report(null);
  expect(onlineManager.isOnline()).toBe(true);
});

it('listens no longer once stopped, and leaves nobody offline', async () => {
  await report(false);
  stop();
  expect(mockNetInfo.listeners.size).toBe(0);
  expect(onlineManager.isOnline()).toBe(true);
});
