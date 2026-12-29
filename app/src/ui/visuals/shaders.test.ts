/** @jest-environment ./jest.skia-env.js */
import {
  bowlEffect,
  curtainEffect,
  launchEffect,
  steamEffect,
  steelEffect,
  waterEffect,
} from './shaders';

jest.mock('@shopify/react-native-skia', () =>
  jest.requireActual<{ skiaMock: () => unknown }>('../testing/skiaMock').skiaMock(),
);

/** The uniforms `useFramePlayer` provides. */
const LOOK = ['size', 'map', 'reach', 'ahead'];
const LAST_LOOK = ['aheadLast', 'fresh'];

describe('shaders', () => {
  it.each([
    ['steam', steamEffect, ['R', 't']],
    ['curtain', curtainEffect, ['size', 'open', 't', 'air', 'light', 'near', 'far', 'plate']],
    ['steel', steelEffect, ['R', 'corner', 'tilt', 'back', 'ink']],
    ['bowl', bowlEffect, [...LOOK, 'box']],
    [
      'water',
      waterEffect,
      [...LOOK, ...LAST_LOOK, 'R', 'box', 'bg', 't', 'land', 'al', 'sheen', 'rich'],
    ],
    [
      'launch',
      launchEffect,
      ['size', 'R', 'box', 'ground', 'bg', 'light', 'mirror', 'glow', 'land', 'sheen', 'shown'],
    ],
  ])('the %s shader compiles with the uniforms its component sets', (_, effect, uniforms) => {
    const names = Array.from({ length: effect.getUniformCount() }, (_unused, index) =>
      effect.getUniformName(index),
    );
    expect(names).toEqual(uniforms);
  });
});
