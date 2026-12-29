/** @jest-environment ./jest.skia-env.js */
import { act, fireEvent, screen } from '@testing-library/react-native';
import { shareAsync } from 'expo-sharing';
import { AppState } from 'react-native';

import { listRow } from '@/features/orders/testing/orderRows';
import {
  leaveScreen,
  press,
  reads,
  renderScreen,
  resetScreen,
  settle,
} from '@/features/orders/testing/renderScreen';
import { ApiError } from '@/lib/errors';
import { amountsHidden } from '@/lib/amountsHidden';
import { forgetSharedFiles } from '@/lib/sharedFile';
import { disk } from '@/lib/testing/fakeFiles';
import { drawPoster } from '@/ui/visuals/posterDrawing';

import { ShareMonthScreen } from './ShareMonthScreen';

const mockLoaded = { images: true };
jest.mock('@shopify/react-native-skia', () => ({
  ...(jest.requireActual<{ skiaMock: () => object }>('@/ui/testing/skiaMock').skiaMock() as object),
  useFonts: () => 'fonts',
  useImage: (source: unknown) => (source !== null && mockLoaded.images ? 'image' : null),
}));
jest.mock('@/ui/DensityCanvas', () => ({ DensityCanvas: () => null }));
jest.mock('@/ui/visuals/posterDrawing', () => ({ drawPoster: jest.fn() }));
jest.mock('@/ui/motion/useMotionPolicy', () => ({
  useMotionPolicy: () => ({ reduced: true, lowRam: true, gyro: false }),
}));
jest.mock('@/lib/supabase', () => ({ supabase: {} }));
jest.mock('@/features/orders/queries', () =>
  jest
    .requireActual<typeof import('@/features/orders/testing/renderScreen')>(
      '@/features/orders/testing/renderScreen',
    )
    .queriesModule(),
);
jest.mock('expo-router', () =>
  jest
    .requireActual<typeof import('@/features/orders/testing/renderScreen')>(
      '@/features/orders/testing/renderScreen',
    )
    .routerModule(),
);
jest.mock('expo-crypto', () => ({ randomUUID: () => 'one' }));
jest.mock(
  'expo-file-system',
  () =>
    jest.requireActual<typeof import('@/lib/testing/fakeFiles')>('@/lib/testing/fakeFiles')
      .fileSystemModule,
);
jest.mock('expo-sharing', () => ({ shareAsync: jest.fn(() => Promise.resolve()) }));

const draw = jest.mocked(drawPoster);
const share = jest.mocked(shareAsync);
const lastWords = () => draw.mock.lastCall?.[0];
const biryani = (order_id: string) => ({
  order_id,
  raw_name: 'Chicken Biryani',
  variant_raw: null,
  line_kind: 'item' as const,
  unit_price: 48600,
  line_total: 48600,
});

beforeEach(() => {
  resetScreen();
  forgetSharedFiles();
  disk.reset();
  mockLoaded.images = true;
  AppState.currentState = 'active';
  jest.spyOn(Date, 'now').mockReturnValue(Date.parse('2026-12-23T06:30:00Z'));
  share.mockClear();
  draw.mockReset().mockReturnValue({ encodeToBytes: () => new Uint8Array([137, 80]) } as never);
  reads.orders.mockResolvedValue([
    listRow({ id: 'a', grand_total: 48600, ordered_at: '2026-12-10T15:42:00+00:00' }),
    listRow({ id: 'b', grand_total: 20000, ordered_at: '2026-10-10T15:42:00+00:00' }),
  ]);
  reads.dishItems.mockResolvedValue([biryani('a')]);
});
afterEach(async () => {
  await leaveScreen();
  amountsHidden.set(false);
  jest.restoreAllMocks();
});

it('draws the newest month without what it cost, and shares that very picture', async () => {
  let bytes: Uint8Array | undefined;
  share.mockImplementationOnce((uri) => {
    bytes = disk.files.get(uri);
    return Promise.resolve();
  });
  await renderScreen(<ShareMonthScreen />);
  expect(lastWords()).toEqual({
    title: 'December',
    about: '1 order from 1 place',
    dish: 'Chicken Biryani',
    times: 'ordered once',
  });
  expect(draw.mock.lastCall?.[1].photo).toBe('image');
  expect(
    screen.getByLabelText('December, 1 order from 1 place, Chicken Biryani, ordered once'),
  ).toBeOnTheScreen();
  await press('Share the picture');
  expect(share).toHaveBeenCalledWith(
    expect.stringMatching(/\/spendish-month\.png$/),
    expect.objectContaining({ mimeType: 'image/png' }),
  );
  expect(bytes).toEqual(new Uint8Array([137, 80]));
});

it('puts the amount on it when asked, also while amounts are hidden in the app', async () => {
  amountsHidden.set(true);
  await renderScreen(<ShareMonthScreen />);
  await fireEvent.press(screen.getByRole('switch', { name: /^Show amounts/ }));
  await settle();
  expect(lastWords()?.about).toBe('1 order, ₹486');
});

it('offers the months with orders, and draws an empty plate for a dish it does not know', async () => {
  await renderScreen(<ShareMonthScreen />);
  await press('December, pick another month');
  expect(screen.queryByRole('radio', { name: /^November/ })).toBeNull();
  await press(/^October 2026/, 'radio');
  expect(lastWords()).toMatchObject({ title: 'October', dish: null });
  expect(draw.mock.lastCall?.[1].photo).toBeNull();
});

it('waits for the photo, so that nobody shares an empty plate', async () => {
  mockLoaded.images = false;
  await renderScreen(<ShareMonthScreen />);
  expect(draw).not.toHaveBeenCalled();
  expect(screen.getByRole('button', { name: 'Share the picture' })).toBeDisabled();
});

it('says why nothing was shared', async () => {
  share.mockRejectedValueOnce(new Error('no menu'));
  await renderScreen(<ShareMonthScreen />);
  await press('Share the picture');
  expect(screen.getByRole('alert')).toBeOnTheScreen();
  await press('Share the picture');
  expect(screen.queryByRole('alert')).toBeNull();
});

it('says when there is no month yet, and when the orders could not be read', async () => {
  reads.orders.mockResolvedValue([]);
  await renderScreen(<ShareMonthScreen />);
  expect(screen.getByText(/There is no month to show yet/)).toBeOnTheScreen();
  await act(leaveScreen);
  reads.orders.mockRejectedValue(new ApiError('unexpected', 400));
  await renderScreen(<ShareMonthScreen />);
  reads.orders.mockResolvedValue([listRow({ id: 'a' })]);
  await press('Try again');
  expect(screen.getByRole('button', { name: 'Share the picture' })).toBeEnabled();
});
