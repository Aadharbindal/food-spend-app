import { z } from 'zod';

import { secureItems } from '@/features/auth/testing/fakeSecureStore';

import { phoneStore } from './phoneStore';

jest.mock(
  'expo-secure-store',
  () =>
    jest.requireActual<typeof import('@/features/auth/testing/fakeSecureStore')>(
      '@/features/auth/testing/fakeSecureStore',
    ).secureStoreModule,
);

const store = phoneStore('test-key', 'colour', z.string().nullable());
beforeEach(() => secureItems.clear());

it('keeps one value, for the user it is of', async () => {
  expect(await store.read('a')).toBeUndefined();
  await store.save('a', 'red');
  expect(await store.read('a')).toBe('red');
  expect(await store.read('b')).toBeUndefined();
  await store.save('b', null);
  expect(await store.read('b')).toBeNull();
  expect(await store.read('a')).toBeUndefined();
});

it('forgets, and takes what it cannot read for nothing', async () => {
  await store.save('a', 'red');
  await store.forget();
  expect(secureItems.size).toBe(0);
  for (const broken of ['not json', '{"userId":"a","colour":7}']) {
    secureItems.set('test-key', broken);
    expect(await store.read('a')).toBeUndefined();
  }
});
