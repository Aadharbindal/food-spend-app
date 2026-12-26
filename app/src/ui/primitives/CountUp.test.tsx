import { act, render, screen } from '@testing-library/react-native';

import { formatMoney } from '@/lib/format';

import { CurtainContext } from '../motion/curtain';
import { tokens } from '../tokens';
import { CountUp } from './CountUp';

const mockPolicy = { reduced: false, lowRam: false, gyro: true };
jest.mock('../motion/useMotionPolicy', () => ({ useMotionPolicy: () => mockPolicy }));

/** What is drawn; the hidden copy that keeps its place is left out. */
const shown = () => String(screen.getByTestId('count-up').props.children);
const after = (ms: number) => act(async () => jest.advanceTimersByTime(ms));

beforeEach(() => {
  jest.useFakeTimers();
  mockPolicy.reduced = false;
});
afterEach(() => jest.useRealTimers());

describe('CountUp', () => {
  it('counts from nothing to the number, and ends exactly on it', async () => {
    await render(<CountUp to={39125} step={100} format={formatMoney} />);
    expect(shown()).toBe('₹0');
    await after(tokens.motion.duration.count / 10);
    // Whole rupees on the way: paise would only flicker.
    expect(shown()).toMatch(/^₹[1-9]\d*$/);
    expect(shown()).not.toBe('₹391.25');
    await after(tokens.motion.duration.count);
    expect(shown()).toBe('₹391.25');
  });

  it('waits for the opening film to make way', async () => {
    const behind = (covered: boolean) => (
      <CurtainContext value={covered}>
        <CountUp to={12} format={String} />
      </CurtainContext>
    );
    const { rerender } = await render(behind(true));
    await after(2 * tokens.motion.duration.count);
    expect(shown()).toBe('0');
    await rerender(behind(false));
    await after(tokens.motion.duration.count + 100);
    expect(shown()).toBe('12');
  });

  it('is there at once with Reduce motion on', async () => {
    mockPolicy.reduced = true;
    await render(<CountUp to={12} format={(orders) => `+${orders}`} />);
    expect(shown()).toBe('+12');
  });

  it('keeps the place of the final number, so nothing around it moves', async () => {
    await render(<CountUp to={12} format={String} variant="hero" />);
    const place = screen.getByText('12', { includeHiddenElements: true });
    expect(place).toHaveStyle({ opacity: 0, fontSize: tokens.size.hero.fontSize });
    expect(screen.queryByText('12')).toBeNull();
  });
});
