import { tokens } from '../tokens';
import { orbitOf, orbitPlace } from './orbit';

const { full, logo, dish, reach } = tokens.size.orbit;
const quarter = tokens.motion.orbit.round / 4000;

it('is at full size in a high stage', () => {
  expect(orbitOf({ width: 412, height: full + 100 })).toMatchObject({ logo, dish, across: reach });
});

it.each([
  { width: 360, height: 124 },
  { width: 320, height: 150 },
  { width: 412, height: 420 },
])('keeps every dish inside a stage of $width x $height', (stage) => {
  const orbit = orbitOf(stage);
  for (let second = 0; second < 48; second += 1) {
    const { x, y, scale } = orbitPlace(orbit, 0, second);
    const half = (orbit.dish * scale) / 2;
    expect(Math.abs(x) + half).toBeLessThanOrEqual(stage.width / 2);
    expect(Math.abs(y) + half).toBeLessThanOrEqual(stage.height / 2);
  }
  expect(orbit.logo).toBeLessThan(stage.height);
});

it('is never less than nothing, before a stage has a size', () => {
  expect(orbitOf({ width: 0, height: 0 })).toMatchObject({ across: 0, down: 0 });
});

it('brings a dish round in front of the logo, large and bright, then behind it', () => {
  const orbit = orbitOf({ width: 412, height: 400 });
  expect(orbitPlace(orbit, 0, quarter)).toMatchObject({ front: true, scale: 1, light: 1 });
  const back = orbitPlace(orbit, 0, quarter * 3);
  expect(back.front).toBe(false);
  expect(back.scale).toBeCloseTo(tokens.motion.orbit.far.size);
});
