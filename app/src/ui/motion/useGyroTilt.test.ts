import { act, render, renderHook, screen } from '@testing-library/react-native';
import { createElement } from 'react';
import { StyleSheet, type ViewStyle } from 'react-native';
import Animated, { getAnimatedStyle } from 'react-native-reanimated';

import { tokens } from '../tokens';
import { nextTilt, useGyroTilt } from './useGyroTilt';
import type { MotionPolicy } from './useMotionPolicy';
import { useTiltStyle } from './useTiltStyle';

type Listener = (reading: { x: number; y: number; z: number }) => void;

const mockSensor: { listener: Listener | null; remove: jest.Mock; interval: number | null } = {
  listener: null,
  remove: jest.fn(),
  interval: null,
};
jest.mock('expo-sensors', () => ({
  Gyroscope: {
    setUpdateInterval: (ms: number) => {
      mockSensor.interval = ms;
    },
    addListener: (listener: Listener) => {
      mockSensor.listener = listener;
      return { remove: mockSensor.remove };
    },
  },
}));

const mockPolicy: MotionPolicy = { reduced: false, lowRam: false, gyro: true };
jest.mock('./useMotionPolicy', () => ({ useMotionPolicy: () => mockPolicy }));

const MAX = tokens.motion.parallax.maxTiltDeg;

beforeEach(() => {
  mockSensor.listener = null;
  mockSensor.remove.mockClear();
  mockPolicy.gyro = true;
});

describe('nextTilt', () => {
  it('adds the turn in degrees and eases the old tilt back towards level', () => {
    expect(nextTilt(0, Math.PI / 180, 1)).toBeCloseTo(1);
    expect(Math.abs(nextTilt(4, 0, 0.033))).toBeLessThan(4);
  });

  it('never tilts past the parallax token', () => {
    expect(nextTilt(0, 100, 1)).toBe(MAX);
    expect(nextTilt(0, -100, 1)).toBe(-MAX);
  });
});

describe('useGyroTilt', () => {
  it('follows the gyroscope while the policy allows it, and stops listening on unmount', async () => {
    const { result, unmount } = await renderHook(() => useGyroTilt());
    expect(mockSensor.listener).not.toBeNull();
    expect(mockSensor.interval).toBeGreaterThan(0);

    await act(async () => mockSensor.listener?.({ x: 100, y: -100, z: 0 }));
    expect(result.current.tiltX.value).toBe(MAX);
    expect(result.current.tiltY.value).toBe(-MAX);

    await unmount();
    expect(mockSensor.remove).toHaveBeenCalledTimes(1);
  });

  it('stays level and never subscribes when the policy turns the gyroscope off', async () => {
    mockPolicy.gyro = false;
    const { result } = await renderHook(() => useGyroTilt());
    expect(mockSensor.listener).toBeNull();
    expect(result.current.tiltX.value).toBe(0);
  });

  it('stays level when the caller does not ask for tilt', async () => {
    await renderHook(() => useGyroTilt(false));
    expect(mockSensor.listener).toBeNull();
  });
});

/** A view tilted by useTiltStyle, so the test can read the style it ends up with. */
function Tilted({ enabled }: { enabled?: boolean }) {
  return createElement(Animated.View, { testID: 'tilted', style: useTiltStyle(enabled) });
}

// Reanimated's Jest build takes the rendered element; its published type is the web stub's.
const animatedStyleOf = getAnimatedStyle as unknown as (element: unknown) => ViewStyle;

function tiltTransform() {
  return StyleSheet.flatten(animatedStyleOf(screen.getByTestId('tilted')))?.transform;
}

describe('useTiltStyle', () => {
  afterEach(() => jest.useRealTimers());

  it('sees the element from the parallax perspective and turns it with the gyroscope', async () => {
    // Reanimated applies a changed shared value to the style on the next frame.
    jest.useFakeTimers();
    await render(createElement(Tilted));
    expect(tiltTransform()).toEqual([
      { perspective: tokens.motion.parallax.perspective },
      { rotateX: '0deg' },
      { rotateY: '0deg' },
    ]);

    await act(async () => mockSensor.listener?.({ x: 100, y: -100, z: 0 }));
    await act(async () => jest.advanceTimersByTime(tokens.motion.duration.fast));
    expect(tiltTransform()).toEqual([
      { perspective: tokens.motion.parallax.perspective },
      { rotateX: `${MAX}deg` },
      { rotateY: `${-MAX}deg` },
    ]);
  });

  it('stays level when disabled', async () => {
    await render(createElement(Tilted, { enabled: false }));
    expect(mockSensor.listener).toBeNull();
    expect(tiltTransform()).toContainEqual({ rotateX: '0deg' });
  });
});
