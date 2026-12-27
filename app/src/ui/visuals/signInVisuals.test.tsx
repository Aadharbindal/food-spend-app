import { fireEvent, render, screen } from '@testing-library/react-native';

import { DishOrbit } from './DishOrbit';
import { Envelope } from './Envelope';

jest.mock('expo-router', () => ({ useIsFocused: () => true }));

const hidden = { includeHiddenElements: true };

it('draws the dishes once the stage has a size, and tells screen readers nothing', async () => {
  await render(<DishOrbit />);
  expect(screen.queryByTestId('orbit-path', hidden)).toBeNull();
  await fireEvent(screen.getByTestId('dish-orbit', hidden), 'layout', {
    nativeEvent: { layout: { width: 360, height: 320 } },
  });
  expect(screen.getByTestId('orbit-path', hidden)).toBeTruthy();
  expect(screen.queryByTestId('dish-orbit')).toBeNull();
});

it('keeps the envelope from screen readers: the title says it', async () => {
  await render(<Envelope />);
  expect(screen.getByTestId('envelope', hidden)).toBeTruthy();
  expect(screen.queryByTestId('envelope')).toBeNull();
});
