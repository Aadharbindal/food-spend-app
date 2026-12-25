/** @jest-environment ./jest.skia-env.js */
import { bowlEffect, moneyBarEffect, steamEffect, waterEffect } from './shaders';

jest.mock('@shopify/react-native-skia', () =>
  jest.requireActual<{ skiaMock: () => unknown }>('../testing/skiaMock').skiaMock(),
);

/** The uniforms `useFramePlayer` provides. */
const LOOK = ['size', 'map', 'reach', 'ahead'];
const LAST_LOOK = ['aheadLast', 'fresh'];

describe('shaders', () => {
  it.each([
    ['steam', steamEffect, ['R', 't']],
    ['bowl', bowlEffect, [...LOOK, 'box']],
    [
      'water',
      waterEffect,
      [...LOOK, ...LAST_LOOK, 'R', 'box', 'bg', 't', 'land', 'al', 'sheen', 'rich'],
    ],
    ['money bar', moneyBarEffect, ['R', 'px', 'ends', 'pick', 'food', 'fees', 'tax', 'discount']],
  ])('the %s shader compiles with the uniforms its component sets', (_, effect, uniforms) => {
    const names = Array.from({ length: effect.getUniformCount() }, (_unused, index) =>
      effect.getUniformName(index),
    );
    expect(names).toEqual(uniforms);
  });
});
