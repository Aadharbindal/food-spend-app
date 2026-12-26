import {
  amountProblem,
  correctionOf,
  editableLines,
  totalAfter,
  type EditableLine,
} from './corrections';
import { orderDetail } from './testing/orderRows';

const lines = () => editableLines(orderDetail());
const line = (name: string): EditableLine => {
  const found = lines().find((each) => each.name === name);
  if (!found) throw new Error(`no line ${name}`);
  return found;
};

describe('editableLines', () => {
  it('lists the dishes, then the charges, amounts without their sign', () => {
    expect(lines().map(({ name, amount }) => [name, amount])).toEqual([
      ['Paneer Butter Masala', 33900],
      ['Butter Naan', 9800],
      ['Delivery fee', 2900],
      ['Platform fee', 1000],
      ['Packaging', 1460],
      ['Central tax (CGST) on food', 1770],
      ['State tax (SGST) on food', 1770],
      ['Discount', 4000],
    ]);
  });

  it('leaves out the parts of a combo, whose price is in the combo', () => {
    const detail = orderDetail();
    const [first] = detail.items;
    if (!first) throw new Error('no item');
    detail.items.push({ ...first, id: 'part', line_kind: 'combo_component', raw_name: 'Raita' });
    expect(editableLines(detail).map(({ name }) => name)).not.toContain('Raita');
  });
});

describe('correctionOf', () => {
  it('sends only what changed: a new quantity with the line total it makes', () => {
    expect(correctionOf(line('Butter Naan'), { quantity: 3, amount: 14700 })).toEqual({
      items: [{ id: 'item-2', quantity: '3', line_total: 14700 }],
    });
  });

  it('sets the price of one when the total was typed', () => {
    expect(correctionOf(line('Butter Naan'), { quantity: 2, amount: 9000 })).toEqual({
      items: [{ id: 'item-2', line_total: 9000, unit_price: 4500 }],
    });
  });

  it('keeps a discount negative', () => {
    expect(correctionOf(line('Discount'), { quantity: null, amount: 5000 })).toEqual({
      charges: [{ id: 'charge-discount', amount: -5000 }],
    });
  });

  it('is null when nothing changed or the amount is not one', () => {
    expect(correctionOf(line('Butter Naan'), { quantity: 2, amount: 9800 })).toBeNull();
    expect(correctionOf(line('Butter Naan'), { quantity: 2, amount: null })).toBeNull();
    expect(
      correctionOf(line('Delivery fee'), { quantity: null, amount: 100_000_001_00 }),
    ).toBeNull();
  });
});

describe('amountProblem', () => {
  it('refuses what is not an amount, and a discount larger than the order', () => {
    expect(amountProblem(48600, line('Butter Naan'), 9900)).toBeNull();
    expect(amountProblem(48600, line('Butter Naan'), null)).toMatch(/^Type an amount/);
    expect(amountProblem(48600, line('Butter Naan'), 100_000_001_00)).toMatch(/^Type an amount/);
    // ₹40 off now, so ₹526 off leaves nothing to pay.
    expect(amountProblem(48600, line('Discount'), 52600)).toBeNull();
    expect(amountProblem(48600, line('Discount'), 52601)).toBe(
      'The order total can’t go below ₹0.',
    );
  });
});

describe('totalAfter', () => {
  it('moves the order total by the change', () => {
    expect(totalAfter(48600, line('Butter Naan'), 14700)).toBe(53500);
    expect(totalAfter(48600, line('Discount'), 5000)).toBe(47600);
  });
});
