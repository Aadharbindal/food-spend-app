import { fireEvent, render, screen } from '@testing-library/react-native';
import { Text, View } from 'react-native';

import { useLayoutSize } from './useLayoutSize';

/** Shows the size the hook measured. */
function Measured() {
  const [size, onLayout] = useLayoutSize();
  return (
    <View testID="measured" onLayout={onLayout}>
      <Text>{`${size.width}x${size.height}`}</Text>
    </View>
  );
}

function layout(width: number, height: number) {
  return { nativeEvent: { layout: { x: 0, y: 0, width, height } } };
}

describe('useLayoutSize', () => {
  it('is 0x0 before the first layout, then follows the view size', async () => {
    await render(<Measured />);
    expect(screen.getByText('0x0')).toBeTruthy();

    await fireEvent(screen.getByTestId('measured'), 'layout', layout(120, 48));
    expect(screen.getByText('120x48')).toBeTruthy();

    await fireEvent(screen.getByTestId('measured'), 'layout', layout(120, 48));
    expect(screen.getByText('120x48')).toBeTruthy();

    await fireEvent(screen.getByTestId('measured'), 'layout', layout(200, 48));
    expect(screen.getByText('200x48')).toBeTruthy();
  });
});
