import { render, screen } from '@testing-library/react-native';
import { StyleSheet } from 'react-native';

import { SplitBar } from './SplitBar';

const BILL = [
  { name: 'Food', total: 30000, colour: 'white' },
  { name: 'Fees', total: 0, colour: 'red' },
  { name: 'Tax', total: 10000, colour: 'gray' },
  { name: 'Discount', total: -10000, colour: 'green' },
];
const lengths = () =>
  screen
    .getByTestId('split-bar', { includeHiddenElements: true })
    .children.map((part) =>
      typeof part === 'object' ? StyleSheet.flatten(part.props.style).flexGrow : null,
    );

describe('SplitBar', () => {
  it('gives what was taken off its share of the full price, and the rest to the others', async () => {
    await render(<SplitBar parts={BILL} />);
    // ₹400 in full, ₹100 of it taken off: food and tax share the other ₹300 as 3 to 1.
    expect(lengths()).toEqual([22500, 7500, 10000]);
    expect(screen.getByLabelText('Food, ₹300')).toBeOnTheScreen();
    expect(screen.getByLabelText('Discount, −₹100')).toBeOnTheScreen();
    expect(screen.queryByText('Fees')).toBeNull();
  });

  it('is all discount when more was taken off than there was, and nothing for no money', async () => {
    const { rerender } = await render(
      <SplitBar parts={BILL.map((part) => ({ ...part, total: part.total < 0 ? -90000 : 100 }))} />,
    );
    expect(lengths()).toEqual([0, 0, 0, 300]);
    await rerender(<SplitBar parts={BILL.map((part) => ({ ...part, total: 0 }))} />);
    expect(screen.queryByTestId('split-bar', { includeHiddenElements: true })).toBeNull();
  });
});
