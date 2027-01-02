/**
 * Order reads: straight from Supabase with the user's session, RLS limiting every row to the user
 * (M3 spec 7.3). Every select names its columns. Writes go through the API, and after one the
 * affected queries are invalidated, never patched.
 *
 * `pinned_for_feedback` is worked out when the rows are fetched, so a cached result can still
 * show a pin that has since lapsed until the query refetches. The cap is 60 days, so the window
 * for that is small, and any refetch corrects it.
 */
import { useQuery } from '@tanstack/react-query';

import { ApiError } from '@/lib/errors';
import { parseInstant } from '@/lib/format';
import type { ItemRow } from '@/lib/summary';
import { useSampleMode } from '@/lib/sampleMode';
import { storedUserId, supabase } from '@/lib/supabase';
import type { Tables } from '@/types/database';

import { sampleReads } from './sampleOrders';

/** The order list. Invalidating it also refreshes everything else keyed under `'orders'`. */
export const ORDERS_QUERY_KEY = ['orders'] as const;
/** Every item line, for the dishes and the search. Under `'orders'`: see above. */
export const DISH_ITEMS_QUERY_KEY = ['orders', 'items'] as const;
export const FEE_CHARGES_QUERY_KEY = ['orders', 'fees'] as const;
export const orderQueryKey = (id: string) => ['order', id] as const;

/**
 * How long a feedback pin holds an invoice: `public.feedback_pin_cap()` (60 days) in
 * supabase/migrations/20261214130000_feedback_pin_time.sql. Change both together.
 */
export const FEEDBACK_PIN_CAP_DAYS = 60;
const FEEDBACK_PIN_CAP_MS = FEEDBACK_PIN_CAP_DAYS * 24 * 60 * 60 * 1000;

type Feedback = Pick<Tables<'parse_feedback'>, 'status' | 'pinned_at'>;
type SourceRef = Pick<Tables<'order_items'>, 'source_invoice_id'>;
/** The invoice columns the list and the detail read. */
type InvoiceColumns = Pick<
  Tables<'invoices'>,
  | 'id'
  | 'doc_kind'
  | 'file_kind'
  | 'status'
  | 'review_reasons'
  | 'uploaded_at'
  | 'pdf_expires_at'
  | 'pdf_deleted_at'
>;
export type InvoiceState = Omit<InvoiceColumns, 'pdf_expires_at' | 'pdf_deleted_at'> & {
  pinned_for_feedback: boolean;
  /** Until when the original PDF can be opened; null when it is no longer kept or never was one. */
  held_until: string | null;
};

/**
 * Whether open feedback pins the invoice (so its PDF is kept for the report): some open feedback
 * was pinned less than the cap ago. Mirrors `public.active_pin_started_at` being non-null.
 */
export function isPinnedForFeedback(feedback: readonly Feedback[], now: Date): boolean {
  return activePins(feedback, now).length > 0;
}

/** When each pin that still holds the invoice started (epoch ms). */
function activePins(feedback: readonly Feedback[], now: Date): number[] {
  const capStart = now.getTime() - FEEDBACK_PIN_CAP_MS;
  return feedback.flatMap(({ status, pinned_at }) => {
    const start = status === 'open' && pinned_at !== null ? parseInstant(pinned_at) : -Infinity;
    return start > capStart ? [start] : [];
  });
}

/**
 * Until when the invoice's PDF is held: the later of its 30 days and its earliest active pin's
 * end; null when it is not held, and for an order email, which cannot be opened. Mirrors `public.pdf_held_until` (the migration above), whose
 * answer the API does not send with the PDF. An invoice without an expiry never had a PDF stored.
 */
export function pdfHeldUntil(
  invoice: Pick<InvoiceColumns, 'file_kind' | 'pdf_expires_at' | 'pdf_deleted_at'>,
  feedback: readonly Feedback[],
  now: Date,
): string | null {
  if (invoice.file_kind === 'email') return null;
  if (invoice.pdf_expires_at === null || invoice.pdf_deleted_at !== null) return null;
  const pins = activePins(feedback, now);
  const pinEnd = pins.length === 0 ? -Infinity : Math.min(...pins) + FEEDBACK_PIN_CAP_MS;
  const until = Math.max(parseInstant(invoice.pdf_expires_at), pinEnd);
  return until > now.getTime() ? new Date(until).toISOString() : null;
}

/** Where a bill comes among those of its order: the food's (with whatever is on it) first. */
const BILL_ORDER: { readonly [docKind: string]: number | undefined } = {
  delivery_fee_invoice: 1,
  platform_fee_invoice: 2,
};
const billOrder = ({ doc_kind }: { doc_kind: string | null }): number =>
  (doc_kind === null ? undefined : BILL_ORDER[doc_kind]) ?? 0;

/**
 * The order's source invoices (M3 spec 7.8): those its items and charges point at, which are not
 * always the newest. An order billed in several PDFs has one for each of its bills; the others in
 * the list are copies.
 */
export function sourceInvoices<T extends { id: string; doc_kind: string | null }>(
  order: { order_items: readonly SourceRef[]; order_charges: readonly SourceRef[] },
  invoices: readonly T[],
): T[] {
  const ids = new Set(
    [...order.order_items, ...order.order_charges].map(
      ({ source_invoice_id }) => source_invoice_id,
    ),
  );
  return invoices.filter(({ id }) => ids.has(id)).sort((a, b) => billOrder(a) - billOrder(b));
}

/** The name to show: the published shared name, else the one printed on the user's invoice. */
function merchantName(row: {
  merchants: { name_raw: string | null } | null;
  merchant_name_raw: string | null;
}): string | null {
  return row.merchants?.name_raw ?? row.merchant_name_raw;
}

function invoiceState(
  invoice: InvoiceColumns & { parse_feedback: Feedback[] },
  now: Date,
): InvoiceState {
  return {
    id: invoice.id,
    doc_kind: invoice.doc_kind,
    file_kind: invoice.file_kind,
    status: invoice.status,
    review_reasons: invoice.review_reasons,
    uploaded_at: invoice.uploaded_at,
    pinned_for_feedback: isPinnedForFeedback(invoice.parse_feedback, now),
    held_until: pdfHeldUntil(invoice, invoice.parse_feedback, now),
  };
}

/**
 * The error a failed read throws. Status 0 means no response arrived. 401 means the read had no
 * valid token. While the phone still holds a session, that is a token not refreshed yet, for want
 * of a connection: the same to the user, and read again once it is (`useRereadOnRefresh`). Only
 * without a session does `unauthorized` ask them to sign in. A 403 means
 * the signed-in role lacks a grant: signing in again cannot fix that, so it stays `unexpected`.
 * The response text is never kept: it may quote the query, and errors can reach logs.
 */
export async function readFailed(status: number): Promise<ApiError> {
  if (status === 0) return new ApiError('network', 0);
  if (status !== 401) return new ApiError('unexpected', status);
  const user = await storedUserId().catch(() => null);
  return user === null ? new ApiError('unauthorized', status) : new ApiError('network', status);
}

/**
 * Rows per page. PostgREST silently cuts a response at `max_rows` (1000 in
 * supabase/config.jsonc, and Supabase's hosted default), so a page must be no larger, or a cut
 * page would look like the last one. The test pins it to the config.
 */
export const PAGE_SIZE = 1000;

type PageResult<Row> = { data: Row[] | null; error: unknown; status: number };

/**
 * Every row of a read, page by page: `page(from, to)` runs the query with `.range(from, to)`, and
 * reading stops at the first page shorter than `PAGE_SIZE`. The query must have a total order (a
 * unique tie-break), so pages neither overlap nor skip. Any failed page fails the whole read.
 */
async function readAllPages<Row>(
  page: (from: number, to: number) => PromiseLike<PageResult<Row>>,
): Promise<Row[]> {
  const rows: Row[] = [];
  for (let from = 0; ; from += PAGE_SIZE) {
    const { data, error, status } = await page(from, from + PAGE_SIZE - 1);
    if (error !== null || data === null) throw await readFailed(status);
    rows.push(...data);
    if (data.length < PAGE_SIZE) return rows;
  }
}

/** The invoices embed shared by the list and the detail: state plus feedback for the pin. */
const INVOICES_EMBED =
  'invoices!invoices_order_fk(id, doc_kind, file_kind, status, review_reasons, uploaded_at, pdf_expires_at, pdf_deleted_at, parse_feedback(status, pinned_at))';

const ORDER_LIST_COLUMNS = `id, platform, brand, completeness, ordered_at, ordered_at_precision, grand_total, fee_total, discount_total, corrected_at, merchant_name_raw, merchant_city, merchants(name_raw), order_items(raw_name, source_invoice_id), order_charges(source_invoice_id), ${INVOICES_EMBED}`;

export type OrderListRow = Pick<
  Tables<'orders'>,
  | 'id'
  | 'platform'
  | 'brand'
  | 'completeness'
  | 'ordered_at'
  | 'ordered_at_precision'
  | 'grand_total'
  | 'fee_total'
  | 'discount_total'
  | 'merchant_city'
  | 'corrected_at'
> & {
  merchant_name: string | null;
  /** The first dish on the invoice: its photo stands for the order. */
  first_item: string | null;
  /** The state of each invoice its lines come from (`sourceInvoices`). */
  source_invoices: InvoiceState[];
};

/** The order list, newest first. `now` decides which feedback pins are still active. */
export async function fetchOrders(now: Date): Promise<OrderListRow[]> {
  const rows = await readAllPages((from, to) =>
    supabase
      .from('orders')
      .select(ORDER_LIST_COLUMNS)
      .order('ordered_at', { ascending: false })
      .order('id')
      // One item per order is enough: the first names the dish, and they share one source. The
      // charges may come from several bills, so all of them are needed (see sourceInvoices).
      .order('line_no', { referencedTable: 'order_items' })
      .limit(1, { referencedTable: 'order_items' })
      .range(from, to),
  );
  return rows.map((row) => {
    return {
      id: row.id,
      platform: row.platform,
      brand: row.brand,
      completeness: row.completeness,
      merchant_name: merchantName(row),
      ordered_at: row.ordered_at,
      ordered_at_precision: row.ordered_at_precision,
      grand_total: row.grand_total,
      fee_total: row.fee_total,
      discount_total: row.discount_total,
      merchant_city: row.merchant_city,
      corrected_at: row.corrected_at,
      first_item: row.order_items[0]?.raw_name ?? null,
      source_invoices: sourceInvoices(row, row.invoices).map((source) => invoiceState(source, now)),
    };
  });
}

const ORDER_DETAIL_COLUMNS = `id, platform, brand, completeness, ordered_at, ordered_at_precision, item_total, fee_total, tax_total, discount_total, grand_total, corrected_at, merchant_name_raw, merchant_city, merchants(name_raw), order_items(id, line_no, line_kind, parent_item_id, raw_name, variant_raw, quantity, quantity_unit, unit_price, line_total, source_invoice_id), order_charges(id, kind, label_raw, amount, discount_funder, tax_component, taxed_charge_kind, source_invoice_id), ${INVOICES_EMBED}`;

type DetailQueryRow = NonNullable<Awaited<ReturnType<typeof detailQuery>>['data']>;

export type OrderDetail = {
  order: Omit<DetailQueryRow, 'merchants' | 'order_items' | 'order_charges' | 'invoices'> & {
    merchant_name: string | null;
  };
  /** In invoice order (`line_no`). */
  items: DetailQueryRow['order_items'];
  charges: DetailQueryRow['order_charges'];
  /** Every invoice of the order; `sourceInvoices` picks those its lines come from. */
  invoices: InvoiceState[];
};

function detailQuery(id: string) {
  return (
    supabase
      .from('orders')
      .select(ORDER_DETAIL_COLUMNS)
      .eq('id', id)
      .order('line_no', { referencedTable: 'order_items' })
      // Charges have no line number. Without an order, a corrected one would move to the end.
      .order('kind', { referencedTable: 'order_charges' })
      .order('taxed_charge_kind', { referencedTable: 'order_charges' })
      .order('tax_component', { referencedTable: 'order_charges' })
      .order('id', { referencedTable: 'order_charges' })
      .maybeSingle()
  );
}

/** One order with its lines and invoices; null when it does not exist (or is not the user's). */
export async function fetchOrder(id: string, now: Date): Promise<OrderDetail | null> {
  const { data, error, status } = await detailQuery(id);
  if (error) throw await readFailed(status);
  if (data === null) return null;
  const { merchants, order_items, order_charges, invoices, ...order } = data;
  return {
    order: { ...order, merchant_name: merchantName({ merchants, ...order }) },
    items: order_items,
    charges: order_charges,
    invoices: invoices.map((invoice) => invoiceState(invoice, now)),
  };
}

/** Every item line of the user: a dish is looked for, and added up, over all their orders. */
export function fetchDishItems(): Promise<ItemRow[]> {
  return readAllPages((from, to) =>
    supabase
      .from('order_items')
      .select('order_id, raw_name, variant_raw, line_kind, line_total, unit_price')
      .order('id')
      .range(from, to),
  );
}

export type FeeCharge = Pick<Tables<'order_charges'>, 'order_id' | 'kind' | 'label_raw' | 'amount'>;

/** Every fee of the user: the charges in `fee_total`, which are all but discounts and taxes. */
export function fetchFeeCharges(): Promise<FeeCharge[]> {
  return readAllPages((from, to) =>
    supabase
      .from('order_charges')
      .select('order_id, kind, label_raw, amount')
      .not('kind', 'in', '(discount,tax)')
      .order('id')
      .range(from, to),
  );
}

/** Every line of every order, for the spreadsheet: the orders one after the other, line by line. */
export function fetchSheetItems() {
  return readAllPages((from, to) =>
    supabase
      .from('order_items')
      .select('order_id, raw_name, variant_raw, line_kind, quantity, quantity_unit, line_total')
      .order('order_id')
      .order('line_no')
      .order('id')
      .range(from, to),
  );
}

/** Every fee, tax and discount of every order, for the spreadsheet. */
export function fetchSheetCharges() {
  return readAllPages((from, to) =>
    supabase
      .from('order_charges')
      .select('order_id, kind, label_raw, amount, tax_component, taxed_charge_kind')
      .order('order_id')
      .order('kind')
      .order('id')
      .range(from, to),
  );
}

/** The user's own rows, or while they look around the sample ones, which are never mixed in. */
function useRead<Data>(
  queryKey: readonly unknown[],
  read: () => Promise<Data>,
  sample: (now: Date) => Data,
) {
  const sampled = useSampleMode();
  return useQuery<Data>(
    sampled
      ? {
          queryKey: ['sample', ...queryKey],
          queryFn: () => sample(new Date()),
          networkMode: 'always',
        }
      : { queryKey, queryFn: read },
  );
}

export function useOrders() {
  return useRead(ORDERS_QUERY_KEY, () => fetchOrders(new Date()), sampleReads.orders);
}

export function useOrder(id: string) {
  return useRead(
    orderQueryKey(id),
    () => fetchOrder(id, new Date()),
    (now) => sampleReads.order(id, now),
  );
}

export function useDishItems() {
  return useRead(DISH_ITEMS_QUERY_KEY, fetchDishItems, sampleReads.dishItems);
}

export function useFeeCharges() {
  return useRead(FEE_CHARGES_QUERY_KEY, fetchFeeCharges, sampleReads.feeCharges);
}
