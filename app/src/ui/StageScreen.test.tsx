import { act, render, screen, within } from '@testing-library/react-native';
import { DeviceEventEmitter, Text } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { StageScreen } from './StageScreen';
import { StateScreen } from './StateScreen';
import { tokens } from './tokens';

const NAVIGATION_BAR = 48;
const METRICS = {
  frame: { x: 0, y: 0, width: 360, height: 792 },
  insets: { top: 0, left: 0, right: 0, bottom: NAVIGATION_BAR },
};
const LEAST = 200;

const keyboard = (up: boolean) =>
  act(() =>
    DeviceEventEmitter.emit(up ? 'keyboardDidShow' : 'keyboardDidHide', {
      endCoordinates: { height: 300 },
    }),
  );

async function renderStage(): Promise<void> {
  await render(
    <SafeAreaProvider initialMetrics={METRICS}>
      <StageScreen stage={<Text>visual</Text>} stageLeast={LEAST} footer={<Text>action</Text>}>
        <Text>words</Text>
      </StageScreen>
    </SafeAreaProvider>,
  );
}

it('moves the visual off the screen while the keyboard is up, without unmounting it', async () => {
  await renderStage();
  expect(screen.getByTestId('stage')).not.toHaveStyle({ position: 'absolute' });

  await keyboard(true);
  expect(screen.getByTestId('stage')).toHaveStyle({ position: 'absolute', bottom: '100%' });
  expect(screen.getByText('visual', { includeHiddenElements: true })).toBeTruthy();

  await keyboard(false);
  expect(screen.getByTestId('stage')).not.toHaveStyle({ position: 'absolute' });
});

it('gives the visual all the room the words leave, and never less than its least', async () => {
  await renderStage();
  expect(screen.getByTestId('stage')).toHaveStyle({
    minHeight: LEAST,
    flexGrow: 1,
  });
  // Out of the layout, or its full height would count.
  expect(screen.getByTestId('stage').children[0]).toHaveStyle({ position: 'absolute', bottom: 0 });
});

it('pins the action under what scrolls, above the navigation bar or the keyboard', async () => {
  await renderStage();
  const footer = screen.getByTestId('screen-footer');
  expect(within(footer).getByText('action')).toBeTruthy();
  expect(within(screen.getByTestId('screen-scroll')).queryByText('action')).toBeNull();
  expect(footer).toHaveStyle({ paddingBottom: NAVIGATION_BAR + tokens.space.xl });

  await keyboard(true);
  // The keyboard covers the navigation bar.
  expect(footer).toHaveStyle({ paddingBottom: tokens.space.md });
});

it('a message screen pins its actions too', async () => {
  await render(
    <SafeAreaProvider initialMetrics={METRICS}>
      <StateScreen art={null} title="Title" body="Body" footer={<Text>action</Text>} />
    </SafeAreaProvider>,
  );
  expect(within(screen.getByTestId('screen-footer')).getByText('action')).toBeTruthy();
  expect(within(screen.getByTestId('screen-scroll')).getByText('Title')).toBeTruthy();
});
