/** @jest-environment ./jest.skia-env.js */
import { QueryClient } from '@tanstack/react-query';
import { act, fireEvent, screen } from '@testing-library/react-native';

import { apiFetch } from '@/lib/api';
import { ApiError } from '@/lib/errors';
import { NoPdfViewer, openOriginalPdf } from '@/lib/pdfCache';
import { tokens } from '@/ui/tokens';

import { OrderScreen } from './OrderScreen';
import { orderQueryKey, ORDERS_QUERY_KEY } from './queries';
import { invoice, listRow, orderDetail } from './testing/orderRows';
import {
  leaveScreen,
  navigation,
  press,
  reads,
  renderScreen,
  resetScreen,
} from './testing/renderScreen';

jest.mock('@shopify/react-native-skia', () =>
  jest.requireActual<{ skiaMock: () => unknown }>('@/ui/testing/skiaMock').skiaMock(),
);
jest.mock('react-native-reanimated', () => ({
  ...jest.requireActual<object>('react-native-reanimated'),
  __esModule: true, // or its default export is lost
  measure: () => null, // no native views to measure here
}));
jest.mock('@/ui/motion/useMotionPolicy', () => ({
  useMotionPolicy: () => ({ reduced: true, lowRam: true, gyro: false }),
}));
jest.mock('@/lib/supabase', () => ({ supabase: {} }));
jest.mock('@/lib/api', () => ({ apiFetch: jest.fn() }));
jest.mock('@/lib/pdfCache', () => ({
  openOriginalPdf: jest.fn(),
  NoPdfViewer: class NoPdfViewer extends Error {},
}));
const mockOpenUpload = jest.fn();
jest.mock('@/features/upload/useOpenUpload', () => ({ useOpenUpload: () => mockOpenUpload }));
jest.mock('./queries', () =>
  jest
    .requireActual<typeof import('./testing/renderScreen')>('./testing/renderScreen')
    .queriesModule(),
);
jest.mock('expo-router', () =>
  jest
    .requireActual<typeof import('./testing/renderScreen')>('./testing/renderScreen')
    .routerModule(),
);

const api = jest.mocked(apiFetch);
const openPdf = jest.mocked(openOriginalPdf);
const NOW = new Date('2026-12-23T06:30:00Z');
const ORDER = <OrderScreen id="order-1" />;

beforeEach(() => {
  jest.spyOn(Date, 'now').mockReturnValue(NOW.getTime());
  resetScreen();
  mockOpenUpload.mockClear();
  api.mockReset().mockResolvedValue(undefined);
  openPdf.mockReset().mockResolvedValue(true);
  reads.order.mockResolvedValue(orderDetail());
});
afterEach(async () => {
  await leaveScreen();
  jest.restoreAllMocks();
});

const header = (name: string) => screen.getByRole('header', { name });
const sent = () => {
  const [path, init] = api.mock.calls[0] ?? [];
  return { path, body: typeof init?.body === 'string' ? JSON.parse(init.body) : undefined };
};

describe('Order', () => {
  it('shows the restaurant, when, the total, the dishes and the bill', async () => {
    await renderScreen(ORDER);
    expect(header('Dum Pukht House')).toBeOnTheScreen();
    expect(screen.getByText('18 Dec 2026 · 9:12 PM · Zomato · Jaipur')).toBeOnTheScreen();
    expect(screen.getAllByText('₹486').length).toBeGreaterThan(0);
    expect(screen.getByText('11% went to fees')).toBeOnTheScreen();
    expect(screen.getByText('₹40 saved')).toBeOnTheScreen();
    expect(header('2 dishes')).toBeOnTheScreen();
    expect(screen.getByText('Half')).toBeOnTheScreen();
    expect(screen.getByText('Packaging')).toBeOnTheScreen();
    expect(screen.getAllByText('−₹40').length).toBeGreaterThan(0);
    expect(screen.getByText('Total paid')).toBeOnTheScreen();
    expect(screen.queryByText('Other files')).toBeNull();
    expect(screen.queryByText('Check this bill')).toBeNull();
  });

  it('shows what the list already knows while the bill loads', async () => {
    reads.order.mockReturnValue(new Promise(() => undefined));
    await renderScreen(ORDER, (client) => client.setQueryData(ORDERS_QUERY_KEY, [listRow()]));
    expect(header('Dum Pukht House')).toBeOnTheScreen();
    expect(screen.getByText('₹486')).toBeOnTheScreen();
    expect(screen.getByLabelText('Loading the bill')).toBeOnTheScreen();
    expect(screen.queryByText('Delete this order')).toBeNull();
  });

  it('says when the order is gone, also one opened from the cache', async () => {
    reads.order.mockResolvedValue(null);
    const invalidated = jest.spyOn(QueryClient.prototype, 'invalidateQueries');
    await renderScreen(ORDER, (client) =>
      client.setQueryData(orderQueryKey('order-1'), orderDetail(), { updatedAt: 1 }),
    );
    expect(header('This order is no longer here')).toBeOnTheScreen();
    // Home still lists it, so the list is to be read again.
    expect(invalidated).toHaveBeenCalledWith({ queryKey: ORDERS_QUERY_KEY });
    await press('Back to orders');
    expect(navigation.router.back).toHaveBeenCalledTimes(1);
  });

  it('says when the bill cannot be loaded, and tries again', async () => {
    reads.order.mockRejectedValue(new ApiError('unexpected', 400));
    await renderScreen(ORDER);
    expect(header('Couldn’t load the bill')).toBeOnTheScreen();
    reads.order.mockResolvedValue(orderDetail());
    await press('Try again');
    expect(screen.getByText('Total paid')).toBeOnTheScreen();
  });

  it('keeps the saved copy readable offline', async () => {
    reads.order.mockRejectedValue(new ApiError('network', 0));
    await renderScreen(ORDER, (client) =>
      client.setQueryData(orderQueryKey('order-1'), orderDetail(), {
        updatedAt: Date.parse('2026-12-22T15:42:00Z'),
      }),
    );
    expect(screen.getByText('Offline. Showing what was saved 22 Dec · 9:12 PM.')).toBeOnTheScreen();
    expect(screen.getByText('Total paid')).toBeOnTheScreen();
  });

  it('shows an order that cost nothing', async () => {
    const free = { item_total: 0, fee_total: 0, tax_total: 0, discount_total: 0, grand_total: 0 };
    reads.order.mockResolvedValue({ ...orderDetail(free), items: [], charges: [] });
    await renderScreen(ORDER);
    expect(screen.getAllByText('₹0').length).toBeGreaterThan(0);
    expect(screen.queryByText(/went to fees/)).toBeNull();
    expect(screen.queryByText('Correct a value')).toBeNull();
  });
});

describe('the original PDF', () => {
  it("Order shows 'Kept for your report' without a day count when pinned_for_feedback", async () => {
    const held_until = '2027-02-13T10:00:00.000Z';
    reads.order.mockResolvedValue(
      orderDetail({}, [invoice({ pinned_for_feedback: true, held_until })]),
    );
    await renderScreen(ORDER);
    expect(screen.getByText('Kept for your report')).toBeOnTheScreen();
    expect(screen.queryByText(/days? left/)).toBeNull();
    // The exact date shows once the PDF has been opened (spec 7.8).
    await press(/^Original PDF/);
    expect(screen.getByText('Kept until 13 Feb 2027')).toBeOnTheScreen();
  });

  it('does not say it was opened when it was not', async () => {
    openPdf.mockResolvedValue(false); // The app was in the background when the file arrived.
    reads.order.mockResolvedValue(orderDetail({}, [invoice({ pinned_for_feedback: true })]));
    await renderScreen(ORDER);
    await press(/^Original PDF/);
    expect(screen.getByText('Kept for your report')).toBeOnTheScreen();
    expect(screen.queryByText(/^Kept until/)).toBeNull();
    expect(screen.queryByRole('alert')).toBeNull();
    // Nor does a later try that comes to nothing take back that it was.
    openPdf.mockResolvedValueOnce(true);
    await press(/^Original PDF/);
    await press(/^Original PDF/);
    expect(screen.getByText(/^Kept until/)).toBeOnTheScreen();
  });

  it('counts the days it is still kept, and opens it once for two taps', async () => {
    let close: (opened: boolean) => void = () => undefined;
    openPdf.mockReturnValue(new Promise((resolve) => (close = resolve)));
    await renderScreen(ORDER);
    expect(screen.getByText('26 days left')).toBeOnTheScreen();
    const row = screen.getByRole('button', { name: /^Original PDF/ });
    await act(async () => {
      row.props.onClick();
      row.props.onClick();
    });
    expect(screen.getByText('Opening…')).toBeOnTheScreen();
    expect(openPdf).toHaveBeenCalledTimes(1);
    expect(openPdf.mock.calls[0]?.[0]).toBe('inv-1');
    const stillWanted = openPdf.mock.calls[0]?.[1];
    expect(stillWanted?.()).toBe(true);
    navigation.focused = false; // The user went back before it arrived.
    expect(stillWanted?.()).toBe(false);
    await act(async () => close(true));
    expect(screen.queryByText('Opening…')).toBeNull();
    expect(screen.getByText('26 days left')).toBeOnTheScreen();
  });

  it.each([
    ['network', new ApiError('network', 0), /Can’t reach Spendish/],
    ['no viewer', new NoPdfViewer(), /No app on this phone opens PDFs/],
    ['deleted', new ApiError('not_found', 404), 'This PDF is no longer kept.'],
  ])('says why it did not open: %s', async (_, error, message) => {
    openPdf.mockRejectedValue(error);
    await renderScreen(ORDER);
    await press(/^Original PDF/);
    expect(screen.getByRole('alert')).toHaveTextContent(message);
  });

  it('says when it is no longer kept', async () => {
    reads.order.mockResolvedValue(orderDetail({}, [invoice({ held_until: null })]));
    await renderScreen(ORDER);
    expect(screen.getByText('No longer kept')).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: /^Original PDF/ })).toBeDisabled();
  });

  it("Order lists the files its lines do not come from under 'Other files'", async () => {
    const other = invoice({
      id: 'inv-2',
      doc_kind: 'delivery_fee_invoice',
      status: 'needs_review',
      uploaded_at: '2026-12-16T10:00:00Z',
    });
    reads.order.mockResolvedValue(orderDetail({}, [other, invoice()]));
    await renderScreen(ORDER);
    expect(header('Other files')).toBeOnTheScreen();
    expect(screen.getByText('Delivery bill')).toBeOnTheScreen();
    expect(screen.getByText('Added 16 Dec 2026 · Needs review · 26 days left')).toBeOnTheScreen();
    // Its own state, not the order's.
    expect(screen.queryByText('Check this bill')).toBeNull();

    await press('Delete the delivery bill added 16 Dec 2026');
    expect(api).not.toHaveBeenCalled();
    await press('Delete file');
    expect(sent().path).toBe('/v1/invoices/inv-2');
    expect(screen.queryByText('Delete this file?')).toBeNull();
    expect(navigation.router.back).not.toHaveBeenCalled();
  });
});

describe('an order billed in several PDFs', () => {
  const food = invoice({ doc_kind: 'merchant_tax_invoice' });
  const delivery = invoice({ id: 'inv-2', doc_kind: 'delivery_fee_invoice' });
  const toing = { platform: 'swiggy', brand: 'toing' } as const;
  const billed = (more: Parameters<typeof orderDetail>[0] = {}) => {
    const detail = orderDetail({ ...toing, ...more }, [delivery, food]);
    const charges = detail.charges.map((charge) =>
      charge.kind === 'delivery' ? { ...charge, source_invoice_id: 'inv-2' } : charge,
    );
    return { ...detail, charges };
  };

  it('says the app, opens each bill, and takes none for a copy', async () => {
    reads.order.mockResolvedValue(billed());
    await renderScreen(ORDER);
    expect(screen.getByText('18 Dec 2026 · 9:12 PM · Toing · Jaipur')).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: /^Food bill PDF/ })).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: /^Delivery bill PDF/ })).toBeOnTheScreen();
    expect(screen.queryByText('Other files')).toBeNull();
  });

  it('asks for the email that has the coupons', async () => {
    reads.order.mockResolvedValue(billed());
    await renderScreen(ORDER);
    expect(header('Coupons are not counted yet')).toBeOnTheScreen();
    await press('Add a bill');
    expect(mockOpenUpload).toHaveBeenCalledTimes(1);
  });

  it('asks for nothing once that email is there', async () => {
    reads.order.mockResolvedValue(orderDetail(toing, [invoice({ doc_kind: 'order_summary' })]));
    await renderScreen(ORDER);
    expect(screen.getByText('18 Dec 2026 · 9:12 PM · Toing · Jaipur')).toBeOnTheScreen();
    expect(screen.queryByText('Add a bill')).toBeNull();
  });

  it('reports a problem with the bill it is about', async () => {
    api.mockResolvedValue(undefined);
    reads.order.mockResolvedValue(billed());
    await renderScreen(ORDER);
    await press('Something’s wrong');
    await press('Delivery bill', 'radio');
    await press('Fees', 'radio');
    await press('Send report');
    expect(sent().body).toMatchObject({ invoice_id: 'inv-2', field_path: 'fees' });
  });

  it('says that the food bill is missing, and leads to adding it', async () => {
    reads.order.mockResolvedValue(billed({ completeness: 'fees_only' }));
    await renderScreen(ORDER);
    expect(header('The food bill is missing')).toBeOnTheScreen();
    await press('Add a bill');
    expect(mockOpenUpload).toHaveBeenCalledTimes(1);
  });
});

describe('changing the order', () => {
  it('asks to check a bill that needs review, and why', async () => {
    reads.order.mockResolvedValue(
      orderDetail({}, [
        invoice({ status: 'needs_review', review_reasons: ['unknown_charge_label'] }),
      ]),
    );
    await renderScreen(ORDER);
    expect(header('Check this bill')).toBeOnTheScreen();
    expect(screen.getByText('The total includes a charge we don’t recognise.')).toBeOnTheScreen();
  });

  it('settles the check once the user corrected the bill, which stays correctable', async () => {
    reads.order.mockResolvedValue(
      orderDetail({ corrected_at: '2026-12-20T10:00:00+00:00' }, [
        invoice({ status: 'needs_review' }),
      ]),
    );
    await renderScreen(ORDER);
    expect(screen.queryByText('Check this bill')).toBeNull();
    expect(screen.getByText('You corrected this bill · 20 Dec 2026')).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: 'Correct a value' })).toBeEnabled();
  });

  it('counts a correction once when it went through but its answer was lost', async () => {
    api.mockImplementation(async () => {
      const after = orderDetail({ grand_total: 47600, fee_total: 4360 });
      after.charges = after.charges.map((charge) =>
        charge.kind === 'delivery' ? { ...charge, amount: 1900 } : charge,
      );
      reads.order.mockResolvedValue(after);
      throw new ApiError('network', 0);
    });
    await renderScreen(ORDER);
    await press('Correct a value');
    await press('Delivery fee, ₹29');
    await fireEvent.changeText(screen.getByLabelText('Amount in rupees'), '19');
    await press('Save correction');
    expect(screen.getByText('New order total ₹476')).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: 'Save correction' })).toBeDisabled();
  });

  it('refuses a discount that is larger than the order', async () => {
    await renderScreen(ORDER);
    await press('Correct a value');
    await press('Discount, −₹40');
    await fireEvent.changeText(screen.getByLabelText('Amount in rupees'), '900');
    expect(screen.getByRole('alert')).toHaveTextContent('The order total can’t go below ₹0.');
    expect(screen.queryByText(/^New order total/)).toBeNull();
    expect(screen.getByRole('button', { name: 'Save correction' })).toBeDisabled();
  });

  it('lets nothing be changed while it is being sent', async () => {
    api.mockReturnValue(new Promise(() => undefined));
    await renderScreen(ORDER);
    await press('Something’s wrong');
    await press('Fees', 'radio');
    await press('Send report');
    expect(screen.getByRole('radio', { name: 'Total' })).toBeDisabled();
  });

  it('holds the quantity while a correction is being sent', async () => {
    api.mockReturnValue(new Promise(() => undefined));
    await renderScreen(ORDER);
    await press('Correct a value');
    await press('Butter Naan, ₹98');
    await press('One more');
    await press('Save correction');
    expect(screen.getByRole('button', { name: 'One more' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'One less' })).toBeDisabled();
  });

  it('corrects a quantity: the line, the new total, then the request', async () => {
    await renderScreen(ORDER);
    await press('Correct a value');
    await press('Butter Naan, ₹98');
    await press('One more');
    expect(screen.getByLabelText('Line total in rupees').props.value).toBe('147');
    expect(screen.getByText('New order total ₹535')).toBeOnTheScreen();
    await press('Save correction');
    expect(sent()).toEqual({
      path: '/v1/orders/order-1',
      body: { items: [{ id: 'item-2', quantity: '3', line_total: 14700 }] },
    });
    expect(screen.queryByText('Save correction')).toBeNull();
    expect(screen.getByText(/^Saved\./)).toBeOnTheScreen();
    expect(reads.order).toHaveBeenCalledTimes(2);
  });

  it('never goes under one, and refuses what is not an amount', async () => {
    await renderScreen(ORDER);
    await press('Correct a value');
    await press('Paneer Butter Masala, ₹339');
    expect(screen.getByRole('button', { name: 'One less' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Save correction' })).toBeDisabled();
    await fireEvent.changeText(screen.getByLabelText('Line total in rupees'), '3.999');
    expect(screen.getByRole('alert')).toHaveTextContent('Type an amount like 98 or 98.50.');
    expect(screen.getByRole('button', { name: 'Save correction' })).toBeDisabled();
  });

  it('keeps the sheet and what was typed when a correction fails', async () => {
    api.mockRejectedValue(new ApiError('network', 0));
    await renderScreen(ORDER);
    await press('Correct a value');
    await press('Delivery fee, ₹29');
    await fireEvent.changeText(screen.getByLabelText('Amount in rupees'), '19');
    await press('Save correction');
    expect(screen.getByRole('alert')).toHaveTextContent(/Can’t reach Spendish/);
    expect(screen.getByLabelText('Amount in rupees').props.value).toBe('19');
  });

  it('sends a report without keeping the PDF, unless the user turns that on', async () => {
    await renderScreen(ORDER);
    await press('Something’s wrong');
    expect(screen.getByRole('switch', { name: /^Keep the PDF for checking/ })).not.toBeChecked();
    await press('Fees', 'radio');
    await press('Send report');
    expect(sent().body).toEqual({
      invoice_id: 'inv-1',
      field_path: 'fees',
      note: null,
      pin_pdf: false,
    });
  });

  it('sends a report that keeps the PDF', async () => {
    await renderScreen(ORDER);
    await press('Something’s wrong');
    expect(screen.getByRole('button', { name: 'Send report' })).toBeDisabled();
    await press('Fees', 'radio');
    await fireEvent.changeText(screen.getByLabelText('Add a note (optional)'), '  Fee is ₹5  ');
    // The whole row takes the tap: a switch alone is smaller than a touch target.
    const keep = screen.getByRole('switch', { name: /^Keep the PDF for checking/ });
    expect(keep).toHaveStyle({ minHeight: tokens.size.touchTarget });
    await fireEvent.press(keep);
    expect(keep).toBeChecked();
    await press('Send report');
    expect(sent()).toEqual({
      path: '/v1/feedback',
      body: { invoice_id: 'inv-1', field_path: 'fees', note: 'Fee is ₹5', pin_pdf: true },
    });
    expect(screen.getByText(/^Report sent\./)).toBeOnTheScreen();
  });

  it('asks for a note when nothing on the list fits, and offers no PDF that is gone', async () => {
    reads.order.mockResolvedValue(orderDetail({}, [invoice({ held_until: null })]));
    await renderScreen(ORDER);
    await press('Something’s wrong');
    expect(screen.queryByRole('switch')).toBeNull();
    await press('Something else', 'radio');
    expect(screen.getByRole('button', { name: 'Send report' })).toBeDisabled();
    await fireEvent.changeText(screen.getByLabelText('What did we get wrong?'), 'Wrong app');
    await press('Send report');
    expect(sent().body).toEqual({
      invoice_id: 'inv-1',
      field_path: null,
      note: 'Wrong app',
      pin_pdf: false,
    });
  });

  it('deletes only after a confirmation, then leaves without reading the order again', async () => {
    await renderScreen(ORDER);
    await press('Delete this order');
    expect(api).not.toHaveBeenCalled();
    await press('Keep it');
    expect(screen.queryByText('Delete this order?')).toBeNull();
    await press('Delete this order');
    await press('Delete order');
    expect(sent().path).toBe('/v1/orders/order-1');
    expect(navigation.router.back).toHaveBeenCalledTimes(1);
    expect(reads.order).toHaveBeenCalledTimes(1);
    expect(screen.queryByText('This order is no longer here')).toBeNull();
  });

  it('stays when a delete fails, and goes home when there is nowhere to go back to', async () => {
    api.mockRejectedValueOnce(new ApiError('network', 0));
    navigation.router.canGoBack.mockReturnValueOnce(false);
    await renderScreen(ORDER);
    await press('Delete this order');
    await press('Delete order');
    expect(screen.getByRole('alert')).toHaveTextContent(/Can’t reach Spendish/);
    expect(navigation.router.back).not.toHaveBeenCalled();
    await press('Delete order');
    expect(navigation.router.replace).toHaveBeenCalledWith('/');
  });
});
