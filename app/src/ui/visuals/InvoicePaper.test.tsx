/** @jest-environment ./jest.skia-env.js */
import { render } from '@testing-library/react-native';
import type { SharedValue } from 'react-native-reanimated';

import { InvoicePaper } from './InvoicePaper';
import type { PaperMoment } from './paperScenes';

jest.mock('@shopify/react-native-skia', () =>
  jest.requireActual<{ skiaMock: () => unknown }>('../testing/skiaMock').skiaMock(),
);
jest.mock('../motion/useMotionPolicy', () => ({
  useMotionPolicy: () => ({ reduced: false, lowRam: false, gyro: false }),
}));
/** Ten minutes on the clock. */
jest.mock('../motion/useVisualClock', () => ({
  useVisualClock: () => ({ ref: null, seconds: { value: 600 }, running: true }),
}));
const mockPaper = {} as { moment: SharedValue<PaperMoment> };
jest.mock('./usePaperPlayer', () => ({
  usePaperPlayer: (
    _scene: string,
    _picture: unknown,
    _view: unknown,
    moment: SharedValue<PaperMoment>,
  ) => {
    mockPaper.moment = moment;
    return { value: null };
  },
}));

it('has a pile that never runs out while there are no files', async () => {
  await render(<InvoicePaper scene="drop" />);
  const { at, total } = mockPaper.moment.get();
  expect(at).toBeGreaterThan(300);
  expect(total).toBe(Infinity);
});

it('has a sheet for each file of a batch, and an empty pile at its end', async () => {
  await render(<InvoicePaper scene="drop" sheets={3} progress={3} />);
  expect(mockPaper.moment.get()).toMatchObject({ at: 3, total: 3 });
});
