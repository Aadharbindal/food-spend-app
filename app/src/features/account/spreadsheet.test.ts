import { ordersSheet, type SheetCharge, type SheetItem } from './spreadsheet';

const order = {
  id: 'a',
  platform: 'zomato' as const,
  brand: null,
  merchant_name: 'Dum Pukht, "Old" House',
  merchant_city: 'Jaipur',
  ordered_at: '2026-12-18T20:42:00+00:00',
  ordered_at_precision: 'minute' as const,
  grand_total: 48650,
};
const item = (raw_name: string, line_total: number, more: Partial<SheetItem> = {}): SheetItem => ({
  order_id: 'a',
  raw_name,
  variant_raw: null,
  line_kind: 'item',
  quantity: 1,
  quantity_unit: null,
  line_total,
  ...more,
});
const charge = (
  kind: SheetCharge['kind'],
  label_raw: string,
  amount: number,
  more: Partial<SheetCharge> = {},
): SheetCharge => ({
  order_id: 'a',
  kind,
  label_raw,
  amount,
  tax_component: null,
  taxed_charge_kind: null,
  ...more,
});
const lines = (csv: string) => csv.slice(1).split('\r\n');

it('has a line for each dish, fee, tax and discount, in India time and rupees', () => {
  const csv = ordersSheet(
    [order],
    [item('Paneer', 33950, { variant_raw: 'Half' }), item('Naan', 9800, { quantity: 2 })],
    [
      charge('delivery', 'Delivery charge', 5360),
      charge('tax', 'CGST', 3500, { tax_component: 'cgst' }),
      charge('discount', 'Discount', -4000),
      charge('round_off', 'Round off', 40),
    ],
  );
  // Excel reads the file as UTF-8 only with this mark.
  expect(csv.charCodeAt(0)).toBe(0xfeff);
  const start = '2026-12-19,02:12,Zomato,"Dum Pukht, ""Old"" House",Jaipur';
  expect(lines(csv)).toEqual([
    'Date,Time,App,Restaurant,City,Type,Name,Quantity,Amount (INR)',
    `${start},Dish,Paneer (Half),1,339.50`,
    `${start},Dish,Naan,2,98.00`,
    `${start},Fee,Delivery fee,,53.60`,
    `${start},Tax,Central tax (CGST) on food,,35.00`,
    `${start},Discount,Discount,,-40.00`,
    `${start},Rounding,Round-off,,0.40`,
    '',
  ]);
});

it('adds up to the total of the order, whatever its lines say', () => {
  const csv = ordersSheet(
    [{ ...order, grand_total: 30000 }],
    [item('Combo', 25000), item('In it', 9000, { line_kind: 'combo_component' })],
    [],
  );
  const amounts = lines(csv)
    .slice(1, -1)
    .map((line) => line.split(',').slice(-4));
  expect(amounts).toEqual([
    ['Dish', 'Combo', '1', '250.00'],
    ['Difference', 'Not explained by the invoice', '', '50.00'],
  ]);
});

it('keeps a name from being run as a formula', () => {
  for (const name of ['=1+1', '+91', '-2 naan', '@cmd', '\t=1']) {
    const csv = ordersSheet(
      [{ ...order, merchant_name: name, merchant_city: null, ordered_at_precision: 'date' }],
      [item(name, 48650)],
      [],
    );
    expect(lines(csv)[1]).toBe(`2026-12-19,,Zomato,'${name},,Dish,'${name},1,486.50`);
  }
});

it('leaves out what belongs to no order, and has only the heading without any', () => {
  expect(lines(ordersSheet([], [item('Naan', 100)], []))).toHaveLength(2);
});
