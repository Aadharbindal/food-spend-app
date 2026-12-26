import {
  billLines,
  chargeName,
  copyStatus,
  daysLeft,
  daysLeftText,
  itemNote,
  needsCheck,
  platformName,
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
    [null, null, 'Tax on food'],
  ] as const)('says %s on %s in plain words', (tax_component, taxed_charge_kind, name) => {
    expect(taxName({ tax_component, taxed_charge_kind })).toBe(name);
  });
});

describe('a value the server learned after this version of the app', () => {
  it('gets a plain name', () => {
    expect(platformName('zomato')).toBe('Zomato');
    expect(platformName('swiggy')).toBe('Another app');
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

it('asks for a look only until the user corrected the bill', () => {
  const unsure = invoice({ status: 'needs_review' });
  expect(needsCheck(unsure, null)).toBe(true);
  expect(needsCheck(unsure, '2026-12-20T10:00:00Z')).toBe(false);
  expect(needsCheck(invoice(), null)).toBe(false);
  expect(needsCheck(null, null)).toBe(false);
});

it('counts the last day as one, and never below none', () => {
  expect(daysLeft('2026-12-23T07:00:00Z', NOW)).toBe(1);
  expect(daysLeft('2026-12-22T07:00:00Z', NOW)).toBe(0);
  expect(daysLeftText(1)).toBe('1 day left');
});

it('says what became of a copy and its PDF', () => {
  expect(copyStatus(invoice({ held_until: null }), NOW)).toBe('Read · PDF deleted');
  expect(copyStatus(invoice({ pinned_for_feedback: true }), NOW)).toBe(
    'Read · Kept for your report',
  );
});
