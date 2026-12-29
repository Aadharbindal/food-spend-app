import { tokens } from '../tokens';
import { daylight, lightAt } from './daylight';

const channels = (hex: string) =>
  [1, 3, 5].map((start) => parseInt(hex.slice(start, start + 2), 16));

describe('daylight', () => {
  it('stands behind the plate, inside its edge', () => {
    const { x, y } = lightAt({ angle: 0 }, 100);
    expect(x).toBeCloseTo(0);
    expect(y).toBeCloseTo(-84);
    expect(lightAt({ angle: 58 }, 100).x).toBeGreaterThan(0);
  });

  it('rises on the left in the morning, stands over the plate, and sets on the right', () => {
    expect(daylight(5).angle).toBe(-58);
    expect(daylight(12.5).angle).toBeCloseTo(0);
    expect(daylight(19.99).angle).toBeCloseTo(58, 0);
  });

  it('begins again as the moon at eight, across midnight, until five', () => {
    expect(daylight(20)).toMatchObject({ angle: -58, night: true });
    expect(daylight(0.5).angle).toBeCloseTo(0);
    expect(daylight(4.99)).toMatchObject({ night: true });
    expect(daylight(5).night).toBe(false);
  });

  it('is emerald in the morning and red in the evening, and passes evenly between', () => {
    expect(daylight(9).far).toBe(tokens.color.emerald.toLowerCase());
    expect(daylight(18.5).far).toBe(tokens.color.red.toLowerCase());
    // Half way from 16:00 to 18:30.
    const [four, half] = [16, 18.5].map((hour) => channels(daylight(hour).far)) as [
      number[],
      number[],
    ];
    expect(channels(daylight(17.25).far)).toEqual(
      four.map((value, index) => Math.round((value + (half[index] ?? 0)) / 2)),
    );
    expect(daylight(23).far).toBe(tokens.color.daylight.moon.far);
  });
});
