import { fetchBatchResult } from './batchResult';
import { doneItem } from './testing/queueItem';

const SAVED = '2026-12-25T10:00:00+00:00';
const ORDERED = '2026-12-24T10:00:00+00:00';
const SAVED_MS = Date.parse(SAVED);

type Row = {
  id: string;
  ordered_at: string;
  grand_total: number;
  fee_total: number;
  order_items: { raw_name: string; line_kind: string }[];
  invoices: { id: string; uploaded_at: string }[];
};
const mockRows = new Map<string, Row>();
const mockIn = jest.fn((_: string, ids: string[]) =>
  Promise.resolve({
    data: ids.flatMap((id) => mockRows.get(id) ?? []) as Row[] | null,
    error: null as unknown,
    status: 200,
  }),
);
jest.mock('@/lib/supabase', () => ({
  supabase: { from: () => ({ select: () => ({ in: mockIn }) }) },
}));

function order(n: number, more: Partial<Row> = {}): void {
  mockRows.set(`order-${n}`, {
    id: `order-${n}`,
    ordered_at: ORDERED,
    grand_total: 48600,
    fee_total: 5360,
    order_items: [
      { raw_name: 'Paneer Butter Masala', line_kind: 'item' },
      { raw_name: 'Extra Butter', line_kind: 'addon' },
    ],
    invoices: [{ id: `invoice-${n}`, uploaded_at: SAVED }],
    ...more,
  });
}

beforeEach(() => {
  mockRows.clear();
  mockIn.mockClear();
});

it('adds up the new orders in whole paise', async () => {
  order(1);
  order(2, {
    grand_total: 21250,
    fee_total: 0,
    order_items: [{ raw_name: 'Samosa', line_kind: 'item' }],
  });
  expect(await fetchBatchResult([doneItem(1), doneItem(2)])).toEqual({
    orders: 2,
    added: [
      { id: 'order-1', ordered_at: ORDERED, grand_total: 48600, fee_total: 5360 },
      { id: 'order-2', ordered_at: ORDERED, grand_total: 21250, fee_total: 0 },
    ],
    spent: 69850,
    fees: 5360,
    dishes: 2,
    photos: expect.arrayContaining(['paneer_curry', 'samosa']) as unknown,
  });
});

it('does not count what was there before', async () => {
  order(1);
  // A second copy of an old order's invoice: a new file, not a new order.
  order(2, {
    invoices: [
      { id: 'invoice-2', uploaded_at: SAVED },
      { id: 'old', uploaded_at: '2026-11-01T10:00:00+00:00' },
    ],
  });
  const result = await fetchBatchResult([doneItem(1, { duplicate: true }), doneItem(2)]);
  expect(result).toEqual({ orders: 0, added: [], spent: 0, fees: 0, dishes: 0, photos: [] });
});

it('counts an order whose first answer was lost, by when it was saved', async () => {
  order(1);
  const again = (unansweredSince: number) =>
    fetchBatchResult([doneItem(1, { duplicate: true, unansweredSince })]);
  expect((await again(SAVED_MS - 2_000)).orders).toBe(1);
  expect((await again(SAVED_MS + 60 * 60 * 1000)).orders).toBe(0);
});

it('counts an order once: the same file twice, or two invoices of one order', async () => {
  order(1, {
    invoices: [
      { id: 'invoice-1', uploaded_at: SAVED },
      { id: 'invoice-9', uploaded_at: SAVED },
    ],
  });
  const result = await fetchBatchResult([
    doneItem(1),
    doneItem(1, { duplicate: true }),
    doneItem(9, { orderId: 'order-1' }),
  ]);
  expect(result).toMatchObject({ orders: 1, spent: 48600 });
});

it('leaves out an order that is gone and an invoice without one', async () => {
  const result = await fetchBatchResult([doneItem(1), doneItem(2, { orderId: undefined })]);
  expect(result.orders).toBe(0);
  expect(mockIn).toHaveBeenCalledTimes(1);
});

it('reads a large batch in parts', async () => {
  const done = Array.from({ length: 120 }, (_, n) => doneItem(n));
  done.forEach((_, n) => order(n));
  expect((await fetchBatchResult(done)).orders).toBe(120);
  expect(mockIn.mock.calls.map(([, ids]) => ids.length)).toEqual([50, 50, 20]);
});

it('fails when a read fails, rather than show less', async () => {
  mockIn.mockResolvedValueOnce({ data: null, error: {}, status: 0 });
  await expect(fetchBatchResult([doneItem(1)])).rejects.toMatchObject({ code: 'network' });
});
