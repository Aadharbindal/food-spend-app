import { tokens } from '../tokens';
import { FILM_FRAMES, filmPosition, handOver, launchScene } from './launchMotion';

const { launch } = tokens.motion;
const size = tokens.size.launch;

describe('the opening film', () => {
  it('begins as the splash screen: the first frame, the same size, on a dark table', () => {
    expect(filmPosition(0)).toBe(0);
    const scene = launchScene(0, 0, 360);
    expect(scene).toMatchObject({
      box: [180, size.stage / 2, size.from / 2],
      mirror: 0,
      glow: 0,
      shown: 1,
    });
    expect(scene.land).toBeLessThan(0);
  });

  it('runs its frames at their own pace and stays on the last one', () => {
    expect(filmPosition(500)).toBeCloseTo((0.5 * launch.fps) / FILM_FRAMES);
    const last = (FILM_FRAMES - 1) / FILM_FRAMES;
    expect(filmPosition(launch.ends + launch.leaves)).toBeCloseTo(last);
    // However long the app takes: one frame more would be the whole plate again.
    expect(filmPosition(60_000)).toBeCloseTo(last);
  });

  it('has the S near, lit and complete when the app takes over', () => {
    const scene = launchScene(launch.ends, 0, 360);
    expect(scene.box[2]).toBeCloseTo(size.to / 2);
    expect(scene).toMatchObject({ glow: 1, shown: 1 });
  });

  it('gives way to the app: nothing of it is left, and the app has its own size', () => {
    expect(handOver(0)).toEqual({ film: 1, app: launch.appFrom });
    expect(handOver(1)).toEqual({ film: 0, app: 1 });
    expect(launchScene(launch.ends, 1, 360).shown).toBe(0);
  });
});
