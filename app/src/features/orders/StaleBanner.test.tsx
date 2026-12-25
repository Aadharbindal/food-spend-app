import type { UseQueryResult } from '@tanstack/react-query';
import { act, render, screen } from '@testing-library/react-native';

import { ApiError } from '@/lib/errors';

import { StaleBanner } from './StaleBanner';

jest.mock('@/ui/motion/useMotionPolicy', () => ({
  useMotionPolicy: () => ({ reduced: true, lowRam: true, gyro: false }),
}));

const SAVED = {
  dataUpdatedAt: Date.parse('2026-12-22T15:42:00Z'),
  error: null,
  failureReason: null,
  isFetching: false,
};
const offline = new ApiError('network', 0);
const banner = (state: Partial<UseQueryResult>) => (
  <StaleBanner query={{ ...SAVED, ...state } as UseQueryResult} />
);
const pass = (ms: number) => act(async () => jest.advanceTimersByTime(ms));

beforeEach(() => jest.useFakeTimers());
afterEach(() => jest.useRealTimers());

it('says nothing about a read that is over within two seconds', async () => {
  await render(banner({ isFetching: true }));
  await pass(1_900);
  expect(screen.queryByText(/Showing what was saved/)).toBeNull();
  await screen.rerender(banner({}));
  await pass(5_000);
  expect(screen.queryByText(/Showing what was saved/)).toBeNull();
});

it('does not flash for a first failed try', async () => {
  await render(banner({ isFetching: true, failureReason: offline }));
  expect(screen.queryByText(/Offline/)).toBeNull();
});

it('says after two seconds that it is still trying, and why once it knows', async () => {
  await render(banner({ isFetching: true }));
  await pass(2_000);
  expect(
    screen.getByText('Still refreshing. Showing what was saved 22 Dec · 9:12 PM.'),
  ).toBeOnTheScreen();
  await screen.rerender(banner({ isFetching: true, failureReason: offline }));
  expect(screen.getByText(/^Offline\./)).toBeOnTheScreen();
  await screen.rerender(banner({}));
  expect(screen.queryByText(/Showing what was saved/)).toBeNull();
});

it('counts the two seconds afresh for every read', async () => {
  await render(banner({ isFetching: true }));
  await pass(2_000);
  await screen.rerender(banner({}));
  await screen.rerender(banner({ isFetching: true }));
  expect(screen.queryByText(/Showing what was saved/)).toBeNull();
});

it('says at once that a read finally failed', async () => {
  await render(banner({ error: offline }));
  expect(screen.getByText(/^Offline\./)).toBeOnTheScreen();
  await screen.rerender(banner({ error: new ApiError('unexpected', 500) }));
  expect(screen.getByText(/^Couldn’t refresh\./)).toBeOnTheScreen();
});

it('says nothing when nothing was saved', async () => {
  await render(banner({ dataUpdatedAt: 0, error: offline }));
  expect(screen.queryByText(/Offline/)).toBeNull();
});
