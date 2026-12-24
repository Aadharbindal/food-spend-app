import { act, renderHook } from '@testing-library/react-native';

import { tokens } from '../tokens';
import { nextTilt, useGyroTilt } from './useGyroTilt';
import type { MotionPolicy } from './useMotionPolicy';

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
