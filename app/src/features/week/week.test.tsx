/** @jest-environment ./jest.skia-env.js */
import { screen } from '@testing-library/react-native';

import { secureItems } from '@/features/auth/testing/fakeSecureStore';
import { listRow } from '@/features/orders/testing/orderRows';
import {
  leaveScreen,
  navigation,
  press,
  reads,
  renderScreen,
  resetScreen,
} from '@/features/orders/testing/renderScreen';
import { saveBudget } from '@/lib/budget';
import { ApiError } from '@/lib/errors';
import { indiaDayNumber } from '@/lib/format';
import { saveGoal } from '@/lib/goal';
import { readQuietWeeks } from '@/lib/quietWeeks';

import { WeekScreen } from './WeekScreen';

jest.mock('@shopify/react-native-skia', () =>
  jest.requireActual<{ skiaMock: () => unknown }>('@/ui/testing/skiaMock').skiaMock(),
);
jest.mock('@/lib/supabase', () => ({
  supabase: {},
  storedAccount: () => Promise.resolve({ id: 'user-a', email: null }),
}));
jest.mock(
  'expo-secure-store',
  () =>
    jest.requireActual<typeof import('@/features/auth/testing/fakeSecureStore')>(
      '@/features/auth/testing/fakeSecureStore',
    ).secureStoreModule,
);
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

const day = (date: string) => indiaDayNumber(Date.parse(`${date}T12:00:00+05:30`));
const order = (date: string, grand_total: number) =>
  listRow({ id: date, ordered_at: `${date}T12:00:00+05:30`, grand_total });
/** The week of 14 December, and ₹1,204 in the one before it. */
const ORDERS = [
  order('2026-12-18', 53600),
  order('2026-12-15', 41200),
  order('2026-12-08', 120400),
];
const at = (date: string) =>
  jest.spyOn(Date, 'now').mockReturnValue(Date.parse(`${date}T19:00:00+05:30`));

beforeEach(() => {
  secureItems.clear();
  resetScreen();
  reads.orders.mockResolvedValue(ORDERS);
  at('2026-12-20');
});
afterEach(async () => {
  await leaveScreen();
  jest.restoreAllMocks();
});

it('shows each day of the week, and what it came to', async () => {
  await renderScreen(<WeekScreen />);
  expect(screen.getByText('14 to 20 December')).toBeOnTheScreen();
  expect(screen.getByRole('header', { name: '5 days without ordering' })).toBeOnTheScreen();
  expect(screen.getByLabelText('Tuesday, 1 order, ₹412')).toBeOnTheScreen();
  expect(screen.getByLabelText('Monday, no order')).toBeOnTheScreen();
  expect(screen.getByText('₹948')).toBeOnTheScreen();
  expect(screen.getByText('₹256 less')).toBeOnTheScreen();
  await press('Add an invoice I missed');
  expect(navigation.router.navigate).toHaveBeenCalledWith('/upload');
});

it('says how it stands against the goal and the budget', async () => {
  const from = day('2026-12-07');
  await saveGoal('user-a', { unit: 'week', times: 3, perOrder: 41300, target: 2, from });
  await saveBudget('user-a', 397200);
  await renderScreen(<WeekScreen />);
  expect(screen.getByText('Within your goal')).toBeOnTheScreen();
  expect(screen.getByText('2 orders, your goal is 2')).toBeOnTheScreen();
  expect(screen.getByText('Left in December')).toBeOnTheScreen();
  expect(screen.getByText('₹1,820')).toBeOnTheScreen();
  expect(screen.getByText('11 days to go')).toBeOnTheScreen();
});

it('says when the goal was missed, once the week is over', async () => {
  at('2026-12-22');
  const from = day('2026-12-07');
  await saveGoal('user-a', { unit: 'week', times: 3, perOrder: 41300, target: 1, from });
  await renderScreen(<WeekScreen />);
  expect(screen.getByText('Over your goal')).toBeOnTheScreen();
  expect(screen.getByText('1 of 2 weeks')).toBeOnTheScreen();
});

it('does not praise a week nothing was added to, until the user says so', async () => {
  reads.orders.mockResolvedValue(ORDERS.slice(2));
  await renderScreen(<WeekScreen />);
  expect(screen.getByRole('header', { name: 'Nothing added this week' })).toBeOnTheScreen();
  expect(screen.queryByText(/than the week before/)).toBeNull();
  await press('I didn’t order');
  expect(screen.getByRole('header', { name: 'A week without ordering' })).toBeOnTheScreen();
  expect(screen.getByText('Less than the week before')).toBeOnTheScreen();
  expect(await readQuietWeeks('user-a')).toEqual([day('2026-12-14')]);
});

it('does not let a week be called empty before its last day', async () => {
  at('2026-12-19');
  reads.orders.mockResolvedValue(ORDERS.slice(2));
  await renderScreen(<WeekScreen />);
  expect(screen.queryByRole('button', { name: 'I didn’t order' })).toBeNull();
  expect(screen.getByLabelText('Sunday, still to come')).toBeOnTheScreen();
});

it('says so when the phone cannot keep that', async () => {
  reads.orders.mockResolvedValue([]);
  await renderScreen(<WeekScreen />);
  jest.spyOn(secureItems, 'set').mockImplementationOnce(() => {
    throw new Error('full');
  });
  await press('I didn’t order');
  expect(screen.getByText(/couldn’t be saved on this phone/)).toBeOnTheScreen();
  expect(screen.getByRole('header', { name: 'Nothing added this week' })).toBeOnTheScreen();
});

it('offers another try when the orders cannot be loaded', async () => {
  reads.orders.mockRejectedValue(new ApiError('unexpected', 400));
  await renderScreen(<WeekScreen />);
  expect(screen.getByText('Couldn’t load your week')).toBeOnTheScreen();
  await press('Back');
  expect(navigation.router.back).toHaveBeenCalled();
});

it('says that it is loading', async () => {
  reads.orders.mockReturnValue(new Promise(() => undefined));
  await renderScreen(<WeekScreen />);
  expect(screen.getByLabelText('Loading your week')).toBeOnTheScreen();
});
