import { secureItems } from '@/features/auth/testing/fakeSecureStore';

import { addQuietWeek, readQuietWeeks } from './quietWeeks';

jest.mock(
  'expo-secure-store',
  () =>
    jest.requireActual<typeof import('@/features/auth/testing/fakeSecureStore')>(
      '@/features/auth/testing/fakeSecureStore',
    ).secureStoreModule,
);

beforeEach(() => secureItems.clear());

it('keeps each week once, for its owner only', async () => {
  await addQuietWeek('user-a', 20801);
  await expect(addQuietWeek('user-a', 20794)).resolves.toEqual([20794, 20801]);
  await expect(addQuietWeek('user-a', 20801)).resolves.toEqual([20794, 20801]);
  await expect(readQuietWeeks('user-b')).resolves.toEqual([]);
});

it('lets the oldest go after two years', async () => {
  const weeks = Array.from({ length: 105 }, (_, index) => index * 7);
  for (const week of weeks) await addQuietWeek('user-a', week);
  await expect(readQuietWeeks('user-a')).resolves.toEqual(weeks.slice(1));
});
