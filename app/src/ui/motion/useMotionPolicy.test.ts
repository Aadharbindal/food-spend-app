import { renderHook } from '@testing-library/react-native';

import { useMotionPolicy } from './useMotionPolicy';

const GIB = 1024 ** 3;

// The two inputs the policy reads: the system "Reduce motion" setting and the device's RAM.
const mockDevice: { totalMemory: number | null } = { totalMemory: 8 * GIB };
let mockReducedMotion = false;

jest.mock('expo-device', () => ({
  get totalMemory() {
    return mockDevice.totalMemory;
  },
}));
jest.mock('react-native-reanimated', () => ({
  useReducedMotion: () => mockReducedMotion,
}));

async function policy() {
  const { result } = await renderHook(() => useMotionPolicy());
  return result.current;
}

beforeEach(() => {
  mockReducedMotion = false;
  mockDevice.totalMemory = 8 * GIB;
});

describe('useMotionPolicy', () => {
  it('allows full motion on a capable phone with Reduce motion off', async () => {
    expect(await policy()).toEqual({ reduced: false, lowRam: false, gyro: true });
  });

  it('reports reduced when Reduce motion is on, and stops following the gyroscope', async () => {
    mockReducedMotion = true;
    expect(await policy()).toEqual({ reduced: true, lowRam: false, gyro: false });
  });

  it('turns the gyroscope off on a phone with less than 3 GiB of RAM', async () => {
    mockDevice.totalMemory = 3 * GIB - 1;
    expect(await policy()).toEqual({ reduced: false, lowRam: true, gyro: false });
  });

  it('treats exactly 3 GiB as enough', async () => {
    mockDevice.totalMemory = 3 * GIB;
    expect(await policy()).toEqual({ reduced: false, lowRam: false, gyro: true });
  });

  it('assumes low RAM when the device does not report its memory', async () => {
    mockDevice.totalMemory = null;
    expect(await policy()).toEqual({ reduced: false, lowRam: true, gyro: false });
  });
});
