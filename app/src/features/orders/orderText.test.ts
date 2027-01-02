import {
  billLines,
  chargeName,
  copyStatus,
  itemNote,
  billName,
  missingBill,
  reviewText,
  taxName,
} from './orderText';
import { invoice, orderDetail } from './testing/orderRows';

const NOW = new Date('2026-12-23T06:30:00Z');

describe('itemNote', () => {
  const one = { variant_raw: null, quantity: 1, quantity_unit: null };

  it('says nothing about one plain dish', () => {
    expect(itemNote(one)).toBe('');
  });

  it('names the variant, the count and its unit', () => {
    expect(itemNote({ ...one, variant_raw: 'Half', quantity: 2 })).toBe('Half · ×2');
    expect(itemNote({ ...one, quantity: 1.5, quantity_unit: 'kg' })).toBe('×1.5 kg');
  });
});

describe('taxName', () => {
  it.each([
    ['cgst', null, 'Central tax (CGST) on food'],
    ['sgst', 'platform', 'State tax (SGST) on platform fee'],
    ['igst', 'packaging', 'Integrated tax (IGST) on packaging'],
    ['cess', 'other', 'Extra tax (cess) on another charge'],
    // An order summary prints all taxes as one amount.
    [null, null, 'Taxes'],
  ] as const)('says %s on %s in plain words', (tax_component, taxed_charge_kind, name) => {
    expect(taxName({ tax_component, taxed_charge_kind })).toBe(name);
  });
});

describe('a value the server learned after this version of the app', () => {
  it('knows its bills', () => {
    expect(billName({ doc_kind: 'delivery_fee_invoice' })).toBe('Delivery bill');
    expect(billName({ doc_kind: 'order_summary' })).toBe('Order summary');
    expect(billName({ doc_kind: 'fee_invoice' })).toBe('Fee bill');
    expect(billName({ doc_kind: null })).toBe('Bill');
  });

  it('asks for the PDF that has what was paid', () => {
    const missing = (
      platform: 'zomato' | 'swiggy',
      completeness: 'complete' | 'merchant_only' | 'fees_only',
      doc_kind: 'merchant_tax_invoice' | 'order_summary' = 'merchant_tax_invoice',
      corrected_at: string | null = null,
    ) => missingBill({ platform, completeness, corrected_at }, [{ doc_kind }]);
    const coupons = 'Coupons are not counted yet';
    expect(missing('swiggy', 'complete')?.title).toBe(coupons);
    expect(missing('swiggy', 'merchant_only')?.title).toBe(coupons);
    expect(missing('swiggy', 'fees_only')?.title).toBe('The food bill is missing');
    expect(missing('swiggy', 'complete', 'order_summary')).toBeNull();
    // Its lines are the user's own now, and the email would not replace them.
    expect(
      missing('swiggy', 'complete', 'merchant_tax_invoice', '2026-12-20T10:00:00Z'),
    ).toBeNull();
    // Zomato's food invoice has the total. Without the food, its summary does.
    expect(missing('zomato', 'complete')).toBeNull();
    expect(missing('zomato', 'merchant_only')).toBeNull();
    expect(missing('zomato', 'fees_only')?.body).toContain('“Bill Summary”');
  });

  it('gets a plain name', () => {
    expect(chargeName({ kind: 'quick_mode', label_raw: 'Quick Mode Fee' })).toBe('Quick mode fee');
    expect(chargeName({ kind: 'rain_fee', label_raw: 'Rain fee' })).toBe('Rain fee');
    expect(taxName({ tax_component: 'cgst', taxed_charge_kind: 'rain_fee' })).toBe(
      'Central tax (CGST) on another charge',
    );
    expect(taxName({ tax_component: 'utgst', taxed_charge_kind: null })).toBe('Tax on food');
  });

  it('does not break the bill or the list of copies', () => {
    const detail = orderDetail();
    const charge = { ...detail.charges[0], kind: 'rain_fee', label_raw: 'Rain fee' };
    const newer = { ...detail, charges: [charge] } as unknown as typeof detail;
    expect(billLines(newer)).toContainEqual(expect.objectContaining({ name: 'Rain fee' }));
    const copy = { ...invoice({ held_until: null }), status: 'archived' };
    expect(copyStatus(copy as unknown as ReturnType<typeof invoice>, NOW)).toBe(
      'Saved · PDF deleted',
    );
  });
});

describe('billLines', () => {
  it('adds the taxes up, and puts the discount last', () => {
    const lines = billLines(orderDetail());
    expect(lines.filter(({ name }) => name === 'Taxes')).toMatchObject([{ amount: 3540 }]);
    expect(lines.at(-1)).toMatchObject({ name: 'Discount', amount: -4000, tone: 'saving' });
    expect(lines[1]?.name).toBe('Butter Naan ×2');
  });

  it('adds up to the total', () => {
    const detail = orderDetail();
    const sum = billLines(detail).reduce((total, { amount }) => total + amount, 0);
    expect(sum).toBe(detail.order.grand_total);
  });
});

it('a charge we do not know keeps its printed name', () => {
  expect(chargeName({ kind: 'other', label_raw: 'Festival charge' })).toBe('Festival charge');
  expect(chargeName({ kind: 'surge', label_raw: 'Rain' })).toBe('Surge fee');
});

it('gives one reason to check a bill, the weightiest first', () => {
  expect(reviewText(['new_fingerprint', 'conflicting_invoice'])).toBe(
    'Two copies of this order disagree.',
  );
  expect(reviewText([])).toBe('Check the numbers on this bill.');
});

it('says what became of a copy and its PDF', () => {
  expect(copyStatus(invoice({ held_until: null }), NOW)).toBe('Read · PDF deleted');
  expect(copyStatus(invoice({ pinned_for_feedback: true }), NOW)).toBe(
    'Read · Kept for your report',
  );
  expect(copyStatus(invoice({ held_until: '2026-12-23T07:00:00Z' }), NOW)).toBe(
    'Read · 1 day left',
  );
});
