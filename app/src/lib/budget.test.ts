import { secureItems } from '@/features/auth/testing/fakeSecureStore';

import {
  BUDGET,
  budgetCrossed,
  budgetRecord,
  budgetState,
  readBudget,
  saveBudget,
  usualMonth,
} from './budget';

jest.mock(
  'expo-secure-store',
  () =>
    jest.requireActual<typeof import('@/features/auth/testing/fakeSecureStore')>(
      '@/features/auth/testing/fakeSecureStore',
    ).secureStoreModule,
);

beforeEach(() => secureItems.clear());

describe('the budget on the phone', () => {
  it('is its owner’s only', async () => {
    await saveBudget('user-a', 900000);
    await expect(readBudget('user-a')).resolves.toBe(900000);
    await expect(readBudget('user-b')).resolves.toBeUndefined();
  });

  it('is none when what is kept makes no sense', async () => {
    await saveBudget('user-a', BUDGET.least - 1);
    await expect(readBudget('user-a')).resolves.toBeUndefined();
  });
});

describe('budgetCrossed', () => {
  it('names the limit that was passed, once', () => {
    expect(budgetCrossed(300000, 399999, 500000)).toBeNull();
    expect(budgetCrossed(300000, 400000, 500000)).toBe('nearly');
    expect(budgetCrossed(400000, 499900, 500000)).toBeNull();
    expect(budgetCrossed(400000, 500000, 500000)).toBe('usedUp');
    expect(budgetCrossed(100000, 600000, 500000)).toBe('usedUp');
    expect(budgetCrossed(500000, 600000, 500000)).toBeNull();
  });
});

describe('budgetState', () => {
  // The 28th of December: today and three more days.
  const spent = [...Array.from({ length: 25 }, () => 500000), 650000, 650000, 718400];
  const run = { days: 31, spent };

  it('says what is left, and for each day to come', () => {
    expect(budgetState(run, 900000, true)).toEqual({
      share: 718400 / 900000,
      left: 181600,
      nearly: false,
      usedUpOn: null,
      perDay: 45400,
    });
  });

  it('is nearly gone from 80% on', () => {
    expect(budgetState(run, 898000, true).nearly).toBe(true);
  });

  it('says on which day it was used up, also when it is spent to the paisa', () => {
    expect(budgetState(run, 650000, true)).toMatchObject({
      left: -68400,
      usedUpOn: 26,
      perDay: null,
    });
    expect(budgetState(run, 718400, true)).toMatchObject({
      share: 1,
      left: 0,
      usedUpOn: 28,
      perDay: null,
    });
  });

  it('leaves all of it for the last day of a month', () => {
    expect(budgetState({ days: 3, spent: [0, 0, 100000] }, 150000, true).perDay).toBe(50000);
  });

  it('has nothing for each day once the month is over', () => {
    expect(budgetState({ days: 3, spent: [0, 0, 100000] }, 150000, false).perDay).toBeNull();
  });
});

describe('usualMonth', () => {
  const now = new Date('2026-12-28T06:30:00Z');
  const order = (ordered_at: string, grand_total: number) => ({
    id: ordered_at,
    ordered_at,
    grand_total,
    fee_total: 0,
  });

  it('is the mean of the months that are over, the empty ones too', () => {
    const orders = [
      order('2026-12-20T10:00:00Z', 999900),
      order('2026-11-20T10:00:00Z', 60000),
      order('2026-09-20T10:00:00Z', 30000),
    ];
    expect(usualMonth(orders, now)).toBe(30000);
  });

  it('is unknown in the first month', () => {
    expect(usualMonth([order('2026-12-20T10:00:00Z', 1)], now)).toBeNull();
    expect(usualMonth([], now)).toBeNull();
  });
});

describe('budgetRecord', () => {
  const now = new Date('2026-12-28T06:30:00Z');
  const months = [
    { month: '2026-07', total: 0 },
    { month: '2026-08', total: 40000 },
    { month: '2026-09', total: 50000 },
    { month: '2026-10', total: 50001 },
    { month: '2026-11', total: 0 },
    { month: '2026-12', total: 90000 },
  ];

  it('counts the months that are over, from the one with the first order', () => {
    expect(budgetRecord(months, '2026-08', now, 50000)).toEqual({ under: 3, of: 4 });
    expect(budgetRecord(months, '2025-01', now, 50000)).toEqual({ under: 4, of: 5 });
  });

  it('is none before a month is over', () => {
    expect(budgetRecord(months, '2026-12', now, 50000)).toBeNull();
  });
});
