import { render, screen } from '@testing-library/react-native';
import { StyleSheet } from 'react-native';

import { PartRows, type Part } from './PartRows';

const BILL: Part[] = [
  { name: 'Food', total: 40000, tone: 'food' },
  { name: 'Fees', total: 0, tone: 'fee' },
  { name: 'Tax', total: 100, tone: 'tax' },
  { name: 'Discount', total: -10000, tone: 'saving' },
];
/** How long the line under a part is; null without one. */
const lineOf = (label: string) => {
  const [, track] = screen.getByLabelText(label).children;
  const fill = typeof track === 'object' ? track.children[0] : undefined;
  return typeof fill === 'object' ? StyleSheet.flatten(fill.props.style).width : null;
};

describe('PartRows', () => {
  it('draws each part as long as its share, one taken off too, and nothing for zero', async () => {
    await render(<PartRows parts={BILL} whole={40000} />);
    expect(lineOf('Food, ₹400')).toBe('100%');
    expect(lineOf('Discount, −₹100')).toBe('25%');
    expect(lineOf('Fees, ₹0')).toBeNull();
    // Little is still to be seen.
    expect(lineOf('Tax, ₹1')).toBe('3%');
  });

  it('draws no line in an empty bill', async () => {
    await render(<PartRows parts={BILL} whole={0} />);
    expect(lineOf('Food, ₹400')).toBeNull();
  });
});
