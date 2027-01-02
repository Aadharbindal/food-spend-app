/** The order of the approved sample, as the queries return it, for tests. */
import type { OrderDetail, OrderListRow } from '../queries';

type Item = OrderDetail['items'][number];
type Charge = OrderDetail['charges'][number];
type Invoice = OrderDetail['invoices'][number];

const SOURCE = 'inv-1';

const item = (
  line_no: number,
  raw_name: string,
  quantity: number,
  unit_price: number,
  more: Partial<Item> = {},
): Item => ({
  id: `item-${line_no}`,
  line_no,
  line_kind: 'item',
  parent_item_id: null,
  raw_name,
  variant_raw: null,
  quantity,
  quantity_unit: null,
  unit_price,
  line_total: unit_price * quantity,
  source_invoice_id: SOURCE,
  ...more,
});

const charge = (
  kind: Charge['kind'],
  label_raw: string,
  amount: number,
  more: Partial<Charge> = {},
): Charge => ({
  id: `charge-${more.tax_component ?? kind}`,
  kind,
  label_raw,
  amount,
  discount_funder: null,
  tax_component: null,
  taxed_charge_kind: null,
  source_invoice_id: SOURCE,
  ...more,
});

export const invoice = (more: Partial<Invoice> = {}): Invoice => ({
  id: SOURCE,
  doc_kind: 'combined',
  file_kind: 'pdf',
  status: 'parsed',
  review_reasons: [],
  uploaded_at: '2026-12-18T16:00:00+00:00',
  pinned_for_feedback: false,
  held_until: '2027-01-17T16:00:00.000Z',
  ...more,
});

/** ₹486: two dishes for ₹437, ₹53.60 in fees, ₹35.40 tax, ₹40 off. */
export function orderDetail(
  order: Partial<OrderDetail['order']> = {},
  invoices: Invoice[] = [invoice()],
): OrderDetail {
  return {
    order: {
      id: 'order-1',
      platform: 'zomato',
      brand: null,
      completeness: 'complete',
      merchant_name: 'Dum Pukht House',
      merchant_name_raw: 'Dum Pukht House',
      merchant_city: 'Jaipur',
      ordered_at: '2026-12-18T15:42:00+00:00',
      ordered_at_precision: 'minute',
      item_total: 43700,
      fee_total: 5360,
      tax_total: 3540,
      discount_total: -4000,
      grand_total: 48600,
      corrected_at: null,
      ...order,
    },
    items: [
      item(1, 'Paneer Butter Masala', 1, 33900, { variant_raw: 'Half' }),
      item(2, 'Butter Naan', 2, 4900),
    ],
    charges: [
      charge('delivery', 'Delivery charge', 2900),
      charge('platform', 'Platform fee', 1000),
      charge('packaging', 'Restaurant Packaging Charge', 1460),
      charge('tax', 'CGST', 1770, { tax_component: 'cgst' }),
      charge('tax', 'SGST', 1770, { tax_component: 'sgst' }),
      charge('discount', 'Discount', -4000, { discount_funder: 'unknown' }),
    ],
    invoices,
  };
}

export function listRow(more: Partial<OrderListRow> = {}): OrderListRow {
  return {
    id: 'order-1',
    platform: 'zomato',
    brand: null,
    completeness: 'complete',
    merchant_name: 'Dum Pukht House',
    ordered_at: '2026-12-18T15:42:00+00:00',
    ordered_at_precision: 'minute',
    grand_total: 48600,
    fee_total: 5360,
    discount_total: 0,
    merchant_city: null,
    corrected_at: null,
    first_item: 'Paneer Butter Masala',
    source_invoices: [invoice()],
    ...more,
  };
}
