import { shareAsync } from 'expo-sharing';
import { AppState } from 'react-native';

import { fetchOrders, fetchSheetCharges, fetchSheetItems } from '@/features/orders/queries';
import { listRow } from '@/features/orders/testing/orderRows';
import { ApiError } from '@/lib/errors';
import { forgetSharedFiles } from '@/lib/sharedFile';
import { disk } from '@/lib/testing/fakeFiles';

import { shareOrdersFile } from './ordersFile';

jest.mock('expo-crypto', () => ({ randomUUID: () => 'one' }));
jest.mock(
  'expo-file-system',
  () =>
    jest.requireActual<typeof import('@/lib/testing/fakeFiles')>('@/lib/testing/fakeFiles')
      .fileSystemModule,
);
jest.mock('expo-sharing', () => ({ shareAsync: jest.fn() }));
jest.mock('@/features/orders/queries', () => ({
  fetchOrders: jest.fn(),
  fetchSheetItems: jest.fn(),
  fetchSheetCharges: jest.fn(),
}));
const share = jest.mocked(shareAsync);

beforeEach(() => {
  AppState.currentState = 'active';
  forgetSharedFiles();
  disk.reset();
  share.mockReset().mockResolvedValue(undefined);
  jest.mocked(fetchOrders).mockResolvedValue([listRow({ id: 'a', grand_total: 20000 })]);
  jest.mocked(fetchSheetItems).mockResolvedValue([
    {
      order_id: 'a',
      raw_name: 'पनीर Tikka',
      variant_raw: null,
      line_kind: 'item',
      quantity: 1,
      quantity_unit: null,
      line_total: 20000,
    },
  ]);
  jest.mocked(fetchSheetCharges).mockResolvedValue([]);
});

it('gives the share menu a file with every order', async () => {
  let text = '';
  share.mockImplementation((uri) => {
    text = new TextDecoder().decode(disk.files.get(uri));
    return Promise.resolve();
  });
  await shareOrdersFile();
  const [uri, options] = share.mock.calls[0] ?? [];
  expect(uri).toMatch(/\/spendish-orders\.csv$/);
  expect(options?.mimeType).toBe('text/csv');
  expect(text).toContain('Restaurant');
  expect(text).toContain('पनीर Tikka,1,200.00');
});

it('shares nothing when a read fails, and leaves no file', async () => {
  jest.mocked(fetchSheetCharges).mockRejectedValue(new ApiError('network', 0));
  await expect(shareOrdersFile()).rejects.toMatchObject({ code: 'network' });
  expect(share).not.toHaveBeenCalled();
  expect(disk.files.size).toBe(0);
});
