import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderHook, waitFor } from '@testing-library/react-native';
import { createElement, type ReactNode } from 'react';

import { ApiError } from '@/lib/errors';

import {
  DISH_ITEMS_QUERY_KEY,
  FEEDBACK_PIN_CAP_DAYS,
  fetchDishItems,
  fetchFeeCharges,
  fetchOrder,
  fetchOrders,
  fetchSheetCharges,
  fetchSheetItems,
  isPinnedForFeedback,
  ORDERS_QUERY_KEY,
  PAGE_SIZE,
  pdfHeldUntil,
  orderQueryKey,
  sourceInvoices,
  useDishItems,
  useOrder,
  useOrders,
} from './queries';

/** Jest's module scope has `__dirname`; the app's types (no Node) do not declare it. */
declare const __dirname: string;

/** One recorded builder call: the method and its arguments. */
type Call = [method: string, ...args: unknown[]];
type Result = { data: unknown; error: unknown; status: number };

/**
 * A stand-in for the Supabase query builder: every call is recorded and returns the builder,
 * and awaiting it gives the next queued result.
 */
const mockCalls: { table: string; calls: Call[] }[] = [];
const mockResults: Result[] = [];
const mockStoredUserId = jest.fn<Promise<string | null>, []>();
jest.mock('@/lib/supabase', () => ({
  storedUserId: () => mockStoredUserId(),
  supabase: {
    from: (table: string) => {
      const entry: { table: string; calls: Call[] } = { table, calls: [] };
      mockCalls.push(entry);
      const builder: Record<string, unknown> = {};
      for (const method of ['select', 'order', 'limit', 'eq', 'not', 'range', 'maybeSingle']) {
        builder[method] = (...args: unknown[]) => {
          entry.calls.push([method, ...args]);
          return builder;
        };
      }
      builder.then = (
        resolve: (value: Result) => unknown,
        reject: (reason: unknown) => unknown,
      ) => {
        const next = mockResults.shift();
        return next === undefined
          ? Promise.reject(new Error('no queued result')).then(resolve, reject)
          : Promise.resolve(next).then(resolve, reject);
      };
      return builder;
    },
  },
}));

function queue(data: unknown, error: unknown = null, status = 200): void {
  mockResults.push({ data, error, status });
}

/** The select string of the only query made. */
function selected(): string {
  expect(mockCalls).toHaveLength(1);
  const select = mockCalls[0]?.calls.find(([method]) => method === 'select');
  return String(select?.[1]);
}

const NOW = new Date('2026-12-23T06:30:00Z');
const DAY_MS = 24 * 60 * 60 * 1000;
const daysBefore = (days: number) => new Date(NOW.getTime() - days * DAY_MS).toISOString();

const OLD_INVOICE = {
  id: 'inv-old',
  doc_kind: 'combined',
  status: 'parsed' as const,
  uploaded_at: '2026-12-01T10:00:00Z',
};
const NEW_INVOICE = {
  id: 'inv-new',
  doc_kind: 'combined',
  status: 'needs_review' as const,
  uploaded_at: '2026-12-20T10:00:00Z',
};

beforeEach(() => {
  mockCalls.length = 0;
  mockResults.length = 0;
  mockStoredUserId.mockReset().mockResolvedValue(null);
});

describe('sourceInvoices', () => {
  it("picks the items' source invoice, not the newest", () => {
    const order = { order_items: [{ source_invoice_id: 'inv-old' }], order_charges: [] };
    expect(sourceInvoices(order, [NEW_INVOICE, OLD_INVOICE])).toEqual([OLD_INVOICE]);
  });

  it("falls back to the charges' source invoice when the order has no items", () => {
    const order = { order_items: [], order_charges: [{ source_invoice_id: 'inv-new' }] };
    expect(sourceInvoices(order, [OLD_INVOICE, NEW_INVOICE])).toEqual([NEW_INVOICE]);
  });

  it('has one for each bill of an order billed in several PDFs, the food first', () => {
    const bill = (id: string, doc_kind: string) => ({ id, doc_kind });
    const fee = bill('fee', 'platform_fee_invoice');
    const delivery = bill('delivery', 'delivery_fee_invoice');
    const food = bill('food', 'merchant_tax_invoice');
    const order = {
      order_items: [{ source_invoice_id: 'food' }],
      order_charges: ['delivery', 'fee', 'food', 'fee'].map((source_invoice_id) => ({
        source_invoice_id,
      })),
    };
    const copy = bill('copy', 'delivery_fee_invoice');
    expect(sourceInvoices(order, [fee, copy, delivery, food])).toEqual([food, delivery, fee]);
  });

  it('has none when nothing points at an invoice, or the invoice is not in the list', () => {
    expect(sourceInvoices({ order_items: [], order_charges: [] }, [OLD_INVOICE])).toEqual([]);
    const order = { order_items: [{ source_invoice_id: 'inv-gone' }], order_charges: [] };
    expect(sourceInvoices(order, [OLD_INVOICE])).toEqual([]);
  });
});

describe('isPinnedForFeedback', () => {
  it('is true for open feedback pinned inside the cap', () => {
    expect(isPinnedForFeedback([{ status: 'open', pinned_at: daysBefore(1) }], NOW)).toBe(true);
    const almostCapped = daysBefore(FEEDBACK_PIN_CAP_DAYS - 0.001);
    expect(isPinnedForFeedback([{ status: 'open', pinned_at: almostCapped }], NOW)).toBe(true);
  });

  it('is false once the cap has passed, as public.active_pin_started_at reads it', () => {
    const capped = daysBefore(FEEDBACK_PIN_CAP_DAYS);
    expect(isPinnedForFeedback([{ status: 'open', pinned_at: capped }], NOW)).toBe(false);
  });

  it('is false for resolved, unpinned or no feedback', () => {
    expect(isPinnedForFeedback([], NOW)).toBe(false);
    expect(isPinnedForFeedback([{ status: 'resolved', pinned_at: daysBefore(1) }], NOW)).toBe(
      false,
    );
    expect(isPinnedForFeedback([{ status: 'open', pinned_at: null }], NOW)).toBe(false);
  });

  it('is true when any one of several feedback rows pins the invoice', () => {
    const feedback = [
      { status: 'resolved' as const, pinned_at: daysBefore(2) },
      { status: 'open' as const, pinned_at: daysBefore(3) },
    ];
    expect(isPinnedForFeedback(feedback, NOW)).toBe(true);
  });
});

describe('pdfHeldUntil mirrors public.pdf_held_until', () => {
  const kept = {
    file_kind: 'pdf' as const,
    pdf_expires_at: '2026-12-31T10:00:00+00:00',
    pdf_deleted_at: null,
  };
  const at = (iso: string) => new Date(iso).toISOString();

  it('is the end of the 30 days, or of the earliest active pin when that is later', () => {
    expect(pdfHeldUntil(kept, [], NOW)).toBe(at(kept.pdf_expires_at));
    // An order email is kept as long, but it cannot be opened.
    expect(pdfHeldUntil({ ...kept, file_kind: 'email' }, [], NOW)).toBeNull();
    const pins = [
      { status: 'open' as const, pinned_at: daysBefore(2) },
      { status: 'open' as const, pinned_at: daysBefore(5) },
      { status: 'resolved' as const, pinned_at: daysBefore(20) },
    ];
    expect(pdfHeldUntil(kept, pins, NOW)).toBe(daysBefore(5 - FEEDBACK_PIN_CAP_DAYS));
  });

  it('is null once the PDF is deleted, expired, or was never stored', () => {
    expect(pdfHeldUntil({ ...kept, pdf_deleted_at: daysBefore(1) }, [], NOW)).toBeNull();
    expect(pdfHeldUntil({ ...kept, pdf_expires_at: daysBefore(1) }, [], NOW)).toBeNull();
    const pin = [{ status: 'open' as const, pinned_at: daysBefore(1) }];
    expect(
      pdfHeldUntil({ ...kept, pdf_expires_at: null, pdf_deleted_at: null }, pin, NOW),
    ).toBeNull();
  });
});

/** An orders row as the list query returns it. */
function listRow(overrides: Record<string, unknown> = {}) {
  return {
    id: 'order-1',
    platform: 'zomato',
    brand: null,
    completeness: 'complete',
    ordered_at: '2026-12-18T15:42:00+00:00',
    ordered_at_precision: 'minute',
    grand_total: 48650,
    fee_total: 5400,
    discount_total: -4000,
    merchant_city: 'Jaipur',
    corrected_at: '2026-12-21T10:00:00+00:00',
    merchant_name_raw: 'Printed Name',
    merchants: { name_raw: 'Published Name' },
    order_items: [{ raw_name: 'Masala Dosa', source_invoice_id: 'inv-old' }],
    order_charges: [{ source_invoice_id: 'inv-old' }],
    invoices: [
      {
        id: 'inv-new',
        doc_kind: 'combined',
        status: 'needs_review',
        review_reasons: ['arithmetic_mismatch'],
        uploaded_at: '2026-12-20T10:00:00+00:00',
        pdf_expires_at: '2027-01-19T10:00:00+00:00',
        pdf_deleted_at: null,
        parse_feedback: [],
      },
      {
        id: 'inv-old',
        doc_kind: 'combined',
        status: 'parsed',
        review_reasons: [],
        uploaded_at: '2026-12-01T10:00:00+00:00',
        pdf_expires_at: '2026-12-31T10:00:00+00:00',
        pdf_deleted_at: null,
        parse_feedback: [{ status: 'open', pinned_at: daysBefore(5) }],
      },
    ],
    ...overrides,
  };
}

describe('fetchOrders', () => {
  it('returns the list rows with the source invoice state, newest order first', async () => {
    queue([listRow()]);
    await expect(fetchOrders(NOW)).resolves.toEqual([
      {
        id: 'order-1',
        platform: 'zomato',
        brand: null,
        completeness: 'complete',
        merchant_name: 'Published Name',
        ordered_at: '2026-12-18T15:42:00+00:00',
        ordered_at_precision: 'minute',
        grand_total: 48650,
        fee_total: 5400,
        discount_total: -4000,
        merchant_city: 'Jaipur',
        corrected_at: '2026-12-21T10:00:00+00:00',
        first_item: 'Masala Dosa',
        source_invoices: [
          {
            id: 'inv-old',
            doc_kind: 'combined',
            status: 'parsed',
            review_reasons: [],
            uploaded_at: '2026-12-01T10:00:00+00:00',
            pinned_for_feedback: true,
            held_until: new Date(NOW.getTime() + 55 * 24 * 60 * 60 * 1000).toISOString(),
          },
        ],
      },
    ]);
    expect(mockCalls[0]?.table).toBe('orders');
    expect(mockCalls[0]?.calls).toContainEqual(['order', 'ordered_at', { ascending: false }]);
    // A tie-break on the key, so pages never overlap or skip a row.
    expect(mockCalls[0]?.calls).toContainEqual(['order', 'id']);
    expect(mockCalls[0]?.calls).toContainEqual(['range', 0, PAGE_SIZE - 1]);
    // One item is enough: all of an order's point at the same invoice.
    expect(mockCalls[0]?.calls).toContainEqual(['limit', 1, { referencedTable: 'order_items' }]);
    // And that item is the first on the invoice: its photo stands for the order.
    expect(mockCalls[0]?.calls).toContainEqual([
      'order',
      'line_no',
      { referencedTable: 'order_items' },
    ]);
    // Its charges may come from several bills, so none may be left out.
    expect(mockCalls[0]?.calls).not.toContainEqual([
      'limit',
      1,
      { referencedTable: 'order_charges' },
    ]);
  });

  it('names its columns and never selects *', async () => {
    queue([]);
    await fetchOrders(NOW);
    expect(selected()).not.toContain('*');
    expect(selected()).toContain('parse_feedback(status, pinned_at)');
  });

  it('shows the printed merchant name when none is published, and null when neither is', async () => {
    queue([
      listRow({ merchants: { name_raw: null } }),
      listRow({ id: 'order-2', merchants: null, merchant_name_raw: null }),
    ]);
    const rows = await fetchOrders(NOW);
    expect(rows.map((row) => row.merchant_name)).toEqual(['Printed Name', null]);
  });

  it('has no source invoice when nothing points at one', async () => {
    queue([listRow({ order_items: [], order_charges: [] })]);
    const [row] = await fetchOrders(NOW);
    expect(row?.source_invoices).toEqual([]);
  });

  it('throws a network error when no response arrived', async () => {
    queue(null, { message: 'TypeError: Network request failed' }, 0);
    const error = await fetchOrders(NOW).catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ code: 'network', status: 0 });
  });

  it('reads every page until one comes back short', async () => {
    const fullPage = Array.from({ length: PAGE_SIZE }, (_, index) =>
      listRow({ id: `order-${index}` }),
    );
    queue(fullPage);
    queue([listRow({ id: 'order-last' })]);
    const rows = await fetchOrders(NOW);
    expect(rows).toHaveLength(PAGE_SIZE + 1);
    expect(rows.at(-1)?.id).toBe('order-last');
    expect(mockCalls).toHaveLength(2);
    expect(mockCalls[0]?.calls).toContainEqual(['range', 0, PAGE_SIZE - 1]);
    expect(mockCalls[1]?.calls).toContainEqual(['range', PAGE_SIZE, 2 * PAGE_SIZE - 1]);
  });

  it('reads one more, empty, page when the last page is exactly full', async () => {
    queue(Array.from({ length: PAGE_SIZE }, (_, index) => listRow({ id: `order-${index}` })));
    queue([]);
    await expect(fetchOrders(NOW)).resolves.toHaveLength(PAGE_SIZE);
    expect(mockCalls).toHaveLength(2);
  });

  it('throws when a later page fails, rather than returning part of the list', async () => {
    queue(Array.from({ length: PAGE_SIZE }, (_, index) => listRow({ id: `order-${index}` })));
    queue(null, { message: 'boom' }, 500);
    await expect(fetchOrders(NOW)).rejects.toMatchObject({ code: 'unexpected', status: 500 });
  });

  it('takes a 401 for a lost connection while the phone still holds the session', async () => {
    mockStoredUserId.mockResolvedValue('user-a');
    queue(null, { message: 'permission denied' }, 401);
    await expect(fetchOrders(NOW)).rejects.toMatchObject({ code: 'network' });
    queue(null, { message: 'permission denied' }, 401);
    await expect(fetchOrder('order-1', NOW)).rejects.toMatchObject({ code: 'network' });
  });

  it('throws unauthorized on a 401 once the session cannot be read either', async () => {
    mockStoredUserId.mockRejectedValue(new Error('storage'));
    queue(null, { message: 'JWT expired' }, 401);
    await expect(fetchOrders(NOW)).rejects.toMatchObject({ code: 'unauthorized' });
  });

  it('throws unauthorized on a 401 without a session, so the screen offers sign-in', async () => {
    queue(null, { message: 'JWT expired' }, 401);
    await expect(fetchOrders(NOW)).rejects.toMatchObject({ code: 'unauthorized', status: 401 });
  });

  it('throws an unexpected error, without the response text, on a failed read', async () => {
    queue(null, { message: 'column orders.secret does not exist' }, 400);
    const error = await fetchOrders(NOW).catch((caught: unknown) => caught);
    expect(error).toMatchObject({ code: 'unexpected', status: 400 });
    expect(String(error)).not.toContain('secret');
  });
});

/** An invoice row without a stored PDF. */
const INVOICE = {
  doc_kind: 'combined',
  file_kind: 'pdf',
  status: 'parsed',
  review_reasons: [],
  uploaded_at: '2026-12-19T10:00:00+00:00',
  pdf_expires_at: null,
  pdf_deleted_at: null,
  parse_feedback: [],
};

/** An orders row as the detail query returns it. */
function detailRow() {
  return {
    id: 'order-1',
    platform: 'zomato',
    brand: null,
    completeness: 'complete',
    ordered_at: '2026-12-18T15:42:00+00:00',
    ordered_at_precision: 'minute',
    item_total: 44000,
    fee_total: 5400,
    tax_total: 3250,
    discount_total: 4000,
    grand_total: 48650,
    corrected_at: null,
    merchant_name_raw: 'Printed Name',
    merchants: null,
    order_items: [{ id: 'item-1', source_invoice_id: 'inv-old', raw_name: 'Dosa' }],
    order_charges: [{ id: 'charge-1', source_invoice_id: 'inv-old', kind: 'delivery' }],
    invoices: [
      { ...INVOICE, id: 'inv-old' },
      {
        ...INVOICE,
        id: 'inv-new',
        doc_kind: 'combined',
        status: 'needs_review',
        review_reasons: ['new_fingerprint'],
        parse_feedback: [{ status: 'open', pinned_at: daysBefore(1) }],
      },
    ],
  };
}

describe('fetchOrder', () => {
  it('returns the order with its items, charges and invoices', async () => {
    queue(detailRow());
    const detail = await fetchOrder('order-1', NOW);
    expect(detail?.order).toMatchObject({
      id: 'order-1',
      merchant_name: 'Printed Name',
      grand_total: 48650,
    });
    expect(detail?.items).toEqual([
      { id: 'item-1', source_invoice_id: 'inv-old', raw_name: 'Dosa' },
    ]);
    expect(detail?.charges).toEqual([
      { id: 'charge-1', source_invoice_id: 'inv-old', kind: 'delivery' },
    ]);
    expect(detail?.invoices).toEqual([
      {
        id: 'inv-old',
        doc_kind: 'combined',
        file_kind: 'pdf',
        status: 'parsed',
        review_reasons: [],
        uploaded_at: INVOICE.uploaded_at,
        pinned_for_feedback: false,
        held_until: null,
      },
      {
        id: 'inv-new',
        doc_kind: 'combined',
        file_kind: 'pdf',
        status: 'needs_review',
        review_reasons: ['new_fingerprint'],
        uploaded_at: INVOICE.uploaded_at,
        pinned_for_feedback: true,
        // No PDF was ever stored, so the pin holds nothing.
        held_until: null,
      },
    ]);
    expect(mockCalls[0]?.calls).toContainEqual(['eq', 'id', 'order-1']);
    expect(mockCalls[0]?.calls).toContainEqual([
      'order',
      'line_no',
      { referencedTable: 'order_items' },
    ]);
    // The same order every time, also after a correction.
    const chargesBy = (mockCalls[0]?.calls ?? []).filter(
      (call) => JSON.stringify(call[2]) === JSON.stringify({ referencedTable: 'order_charges' }),
    );
    expect(chargesBy.map(([, column]) => column)).toEqual([
      'kind',
      'taxed_charge_kind',
      'tax_component',
      'id',
    ]);
    expect(selected()).not.toContain('*');
  });

  it('is null when the order does not exist, or is not the user’s', async () => {
    queue(null);
    await expect(fetchOrder('missing', NOW)).resolves.toBeNull();
  });

  it('throws on a failed read', async () => {
    queue(null, { message: 'boom' }, 500);
    await expect(fetchOrder('order-1', NOW)).rejects.toMatchObject({ code: 'unexpected' });
  });
});

describe('fetchDishItems', () => {
  const line = {
    order_id: 'order-1',
    raw_name: 'Dosa',
    variant_raw: null,
    line_kind: 'item',
    line_total: 15000,
    unit_price: 15000,
  };

  it('reads every item line with named columns, in a stable order', async () => {
    queue([line]);
    await expect(fetchDishItems()).resolves.toEqual([line]);
    expect(mockCalls[0]?.table).toBe('order_items');
    expect(selected()).toBe('order_id, raw_name, variant_raw, line_kind, line_total, unit_price');
    expect(mockCalls[0]?.calls).toContainEqual(['order', 'id']);
    expect(mockCalls[0]?.calls).toContainEqual(['range', 0, PAGE_SIZE - 1]);
  });

  it('reads every page until one comes back short', async () => {
    queue(Array.from({ length: PAGE_SIZE }, () => line));
    queue([line]);
    await expect(fetchDishItems()).resolves.toHaveLength(PAGE_SIZE + 1);
    expect(mockCalls).toHaveLength(2);
    expect(mockCalls[1]?.calls).toContainEqual(['range', PAGE_SIZE, 2 * PAGE_SIZE - 1]);
  });

  it('throws on a failed read', async () => {
    queue(null, { message: 'boom' }, 0);
    await expect(fetchDishItems()).rejects.toMatchObject({ code: 'network' });
  });
});

describe('fetchFeeCharges', () => {
  it('reads every charge that `fee_total` counts: all but discounts and taxes', async () => {
    const charge = { order_id: 'order-1', kind: 'delivery', label_raw: 'Delivery', amount: 3000 };
    queue([charge]);
    await expect(fetchFeeCharges()).resolves.toEqual([charge]);
    expect(mockCalls[0]?.table).toBe('order_charges');
    expect(selected()).toBe('order_id, kind, label_raw, amount');
    expect(mockCalls[0]?.calls).toContainEqual(['not', 'kind', 'in', '(discount,tax)']);
    expect(mockCalls[0]?.calls).toContainEqual(['order', 'id']);
  });
});

describe('what the spreadsheet reads', () => {
  it('is every line, order by order, with a tie-break that keeps the pages apart', async () => {
    queue([{ order_id: 'order-1' }]);
    await expect(fetchSheetItems()).resolves.toEqual([{ order_id: 'order-1' }]);
    expect(mockCalls[0]?.table).toBe('order_items');
    expect(selected()).toBe(
      'order_id, raw_name, variant_raw, line_kind, quantity, quantity_unit, line_total',
    );
    const orders = mockCalls[0]?.calls.filter(([method]) => method === 'order');
    expect(orders?.map(([, column]) => column)).toEqual(['order_id', 'line_no', 'id']);
  });

  it('is every charge, taxes and discounts too', async () => {
    queue([]);
    await fetchSheetCharges();
    expect(mockCalls[0]?.table).toBe('order_charges');
    expect(selected()).toBe('order_id, kind, label_raw, amount, tax_component, taxed_charge_kind');
    expect(mockCalls[0]?.calls.map(([method]) => method)).not.toContain('not');
    expect(mockCalls[0]?.calls).toContainEqual(['order', 'id']);
  });
});

describe('PAGE_SIZE', () => {
  it('is no larger than the PostgREST row cap, or a capped page would look like the last', () => {
    // The app has no Node types (it runs on React Native), so the two Node modules the test
    // needs are typed here by hand.
    const { readFileSync } = jest.requireActual<{
      readFileSync: (path: string, encoding: 'utf8') => string;
    }>('fs');
    const { join } = jest.requireActual<{ join: (...parts: string[]) => string }>('path');
    const config = readFileSync(join(__dirname, '../../../../supabase/config.jsonc'), 'utf8');
    const maxRows = Number(/"max_rows":\s*(\d+)/.exec(config)?.[1]);
    expect(maxRows).toBeGreaterThan(0);
    expect(PAGE_SIZE).toBeLessThanOrEqual(maxRows);
  });
});

describe('query hooks', () => {
  function setup() {
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false, gcTime: Infinity } },
    });
    const wrapper = ({ children }: { children: ReactNode }) =>
      createElement(QueryClientProvider, { client }, children);
    return { client, wrapper };
  }

  it("useOrders caches the list under ['orders']", async () => {
    const { client, wrapper } = setup();
    queue([listRow()]);
    const { result } = await renderHook(() => useOrders(), { wrapper });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(ORDERS_QUERY_KEY).toEqual(['orders']);
    expect(client.getQueryData(['orders'])).toBe(result.current.data);
    expect(result.current.data).toHaveLength(1);
  });

  it("useOrder caches one order under ['order', id]", async () => {
    const { client, wrapper } = setup();
    queue(detailRow());
    const { result } = await renderHook(() => useOrder('order-1'), { wrapper });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(orderQueryKey('order-1')).toEqual(['order', 'order-1']);
    expect(client.getQueryData(['order', 'order-1'])).toBe(result.current.data);
  });

  it("useDishItems sits under ['orders'], so invalidating the orders refreshes it", async () => {
    const { client, wrapper } = setup();
    queue([]);
    const { result } = await renderHook(() => useDishItems(), { wrapper });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(DISH_ITEMS_QUERY_KEY[0]).toBe('orders');
    queue([{ order_id: 'order-1', raw_name: 'Dosa', line_kind: 'item', line_total: 1 }]);
    await client.invalidateQueries({ queryKey: ORDERS_QUERY_KEY });
    // invalidateQueries resolves once the active query has refetched.
    expect(client.getQueryData(DISH_ITEMS_QUERY_KEY)).toHaveLength(1);
  });
});
