import { notifyManager, QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react-native';
import { createElement, type ReactNode } from 'react';

import { apiFetch } from '@/lib/api';
import { ApiError } from '@/lib/errors';

import {
  useCorrectOrder,
  useDeleteInvoice,
  useDeleteOrder,
  useReportProblem,
  type OrderWrite,
} from './mutations';
import { DISH_ITEMS_QUERY_KEY, orderQueryKey, ORDERS_QUERY_KEY } from './queries';

jest.mock('@/lib/supabase', () => ({ supabase: {} }));
jest.mock('@/lib/api', () => ({ apiFetch: jest.fn() }));
const api = jest.mocked(apiFetch);

const ORDER = 'order-1';
let client: QueryClient;

// By default its hooks hear of a change in a timer, which may come after `act` has ended.
beforeAll(() => notifyManager.setScheduler(queueMicrotask));

beforeEach(() => {
  client = new QueryClient();
  for (const key of [ORDERS_QUERY_KEY, DISH_ITEMS_QUERY_KEY, orderQueryKey(ORDER)]) {
    client.setQueryData(key, 'cached');
  }
  api.mockReset().mockResolvedValue(undefined);
});
afterEach(() => client.clear());

const stale = (key: readonly unknown[]) => client.getQueryState(key)?.isInvalidated;

async function renderWrite<Input>(hook: () => OrderWrite<Input>) {
  const wrapper = ({ children }: { children: ReactNode }) =>
    createElement(QueryClientProvider, { client }, children);
  return renderHook(hook, { wrapper });
}

/** Runs the write once and waits until it is over. */
async function run<Input>(hook: () => OrderWrite<Input>, input: Input) {
  const onDone = jest.fn();
  const { result } = await renderWrite(hook);
  await act(async () => result.current.run(input, onDone));
  await waitFor(() => expect(result.current.busy).toBe(false));
  return { onDone, result };
}

function sent() {
  const [path, init] = api.mock.calls[0] ?? [];
  const body = init?.body;
  return { path, method: init?.method, body: typeof body === 'string' ? JSON.parse(body) : body };
}

describe('corrections', () => {
  const patch = { items: [{ id: 'item-1', quantity: '1' }] };

  it("a correction invalidates ['order', id] and ['orders']", async () => {
    const { onDone } = await run(() => useCorrectOrder(ORDER), patch);
    expect(sent()).toEqual({ path: '/v1/orders/order-1', method: 'PATCH', body: patch });
    expect(stale(orderQueryKey(ORDER))).toBe(true);
    expect(stale(ORDERS_QUERY_KEY)).toBe(true);
    expect(stale(DISH_ITEMS_QUERY_KEY)).toBe(true);
    expect(onDone).toHaveBeenCalledTimes(1);
  });

  it('one that fails keeps its error and reads again: it may have been saved all the same', async () => {
    api.mockRejectedValue(new ApiError('network', 0));
    const { onDone, result } = await run(() => useCorrectOrder(ORDER), patch);
    expect(result.current.error).toMatchObject({ code: 'network' });
    expect(onDone).not.toHaveBeenCalled();
    expect(stale(orderQueryKey(ORDER))).toBe(true);
    await act(async () => result.current.reset());
    expect(result.current.error).toBeNull();
  });

  it('a double tap sends one request', async () => {
    const { result } = await renderWrite(() => useCorrectOrder(ORDER));
    await act(async () => {
      result.current.run(patch);
      result.current.run(patch);
    });
    expect(api).toHaveBeenCalledTimes(1);
  });
});

describe('reports', () => {
  it('sends the report and invalidates both keys, as the PDF may now be kept', async () => {
    const report = { invoice_id: 'inv-1', field_path: 'fees', note: null, pin_pdf: true };
    await run(() => useReportProblem(ORDER), report);
    expect(sent()).toEqual({ path: '/v1/feedback', method: 'POST', body: report });
    expect(stale(orderQueryKey(ORDER))).toBe(true);
    expect(stale(ORDERS_QUERY_KEY)).toBe(true);
  });
});

describe('deletes', () => {
  it('leaves the order before anything is read again', async () => {
    const { result } = await renderWrite(() => useDeleteOrder(ORDER));
    let staleWhenLeaving: boolean | undefined;
    await act(async () =>
      result.current.run(undefined, () => {
        staleWhenLeaving = stale(ORDERS_QUERY_KEY);
      }),
    );
    await waitFor(() => expect(result.current.busy).toBe(false));
    expect(sent()).toMatchObject({ path: '/v1/orders/order-1', method: 'DELETE' });
    expect(staleWhenLeaving).toBe(false);
    expect(stale(ORDERS_QUERY_KEY)).toBe(true);
    expect(stale(orderQueryKey(ORDER))).toBe(true);
  });

  it('does not read the deleted order while its screen is still sliding away', async () => {
    const read = jest.fn(() => Promise.resolve('order'));
    client.setQueryDefaults(orderQueryKey(ORDER), { queryFn: read, staleTime: Infinity });
    const observed = client.getQueryCache().find({ queryKey: orderQueryKey(ORDER) });
    expect(observed).toBeDefined();
    const { QueryObserver } =
      jest.requireActual<typeof import('@tanstack/react-query')>('@tanstack/react-query');
    const stop = new QueryObserver(client, {
      queryKey: orderQueryKey(ORDER),
      staleTime: Infinity,
    }).subscribe(() => undefined);
    await run(() => useDeleteOrder(ORDER), undefined);
    expect(read).not.toHaveBeenCalled();
    stop();
  });

  it('counts an order that is already gone as deleted', async () => {
    api.mockRejectedValue(new ApiError('not_found', 404));
    const { onDone, result } = await run(() => useDeleteOrder(ORDER), undefined);
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(result.current.error).toBeNull();
  });

  it('deletes one copy of an invoice and invalidates both keys', async () => {
    const { onDone } = await run(() => useDeleteInvoice(ORDER), 'inv-2');
    expect(sent()).toMatchObject({ path: '/v1/invoices/inv-2', method: 'DELETE' });
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(stale(orderQueryKey(ORDER))).toBe(true);
    expect(stale(ORDERS_QUERY_KEY)).toBe(true);
  });

  it('keeps a refusal to show', async () => {
    api.mockRejectedValue(new ApiError('invoice_processing', 409));
    const { onDone, result } = await run(() => useDeleteInvoice(ORDER), 'inv-2');
    expect(result.current.error).toMatchObject({ code: 'invoice_processing' });
    expect(onDone).not.toHaveBeenCalled();
  });
});
