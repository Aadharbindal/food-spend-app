import { secureItems } from '@/features/auth/testing/fakeSecureStore';

import { indiaDayNumber } from './format';
import { goalState, makeGoal, readGoal, saveGoal, type Goal } from './goal';

jest.mock(
  'expo-secure-store',
  () =>
    jest.requireActual<typeof import('@/features/auth/testing/fakeSecureStore')>(
      '@/features/auth/testing/fakeSecureStore',
    ).secureStoreModule,
);

const day = (date: string) => indiaDayNumber(Date.parse(`${date}T12:00:00+05:30`));
const on = (...dates: string[]) => dates.map((date) => ({ ordered_at: `${date}T12:00:00+05:30` }));
const WEEKLY = { unit: 'week', times: 3, perOrder: 41300 } as const;
const MONDAY = day('2026-11-23');
const goal: Goal = { ...WEEKLY, target: 2, from: MONDAY };

beforeEach(() => secureItems.clear());

describe('the goal on the phone', () => {
  it('is its owner’s only', async () => {
    await saveGoal('user-a', goal);
    await expect(readGoal('user-a')).resolves.toEqual(goal);
    await expect(readGoal('user-b')).resolves.toBeUndefined();
  });

  it('is none when it asks for no less than before', async () => {
    await saveGoal('user-a', { ...goal, target: 3 });
    await expect(readGoal('user-a')).resolves.toBeUndefined();
  });
});

describe('makeGoal', () => {
  it('counts from the next whole week, or from today on a Monday', () => {
    expect(makeGoal(WEEKLY, 2, day('2026-11-18'))).toEqual(goal);
    expect(makeGoal(WEEKLY, 2, MONDAY).from).toBe(MONDAY);
  });

  it('counts months for somebody who orders by the month', () => {
    const made = makeGoal({ ...WEEKLY, unit: 'month' }, 1, day('2026-12-15'));
    expect(made.from).toBe(day('2027-01-01'));
  });
});

describe('goalState', () => {
  const TODAY = day('2026-12-23');

  it('saves what was ordered less than usual in the weeks that are over', () => {
    const orders = [
      ...on('2026-11-24', '2026-11-28'),
      ...on('2026-11-30', '2026-12-01', '2026-12-02', '2026-12-03'),
      ...on('2026-12-08', '2026-12-09'),
      ...on('2026-12-20'),
      ...on('2026-12-21'),
    ];
    expect(goalState(goal, orders, [], TODAY)).toEqual({
      saved: 41300 * (1 + 0 + 1 + 2),
      counted: 4,
      kept: 3,
      past: [
        { start: MONDAY, orders: 2 },
        { start: day('2026-11-30'), orders: 4 },
        { start: day('2026-12-07'), orders: 2 },
        { start: day('2026-12-14'), orders: 1 },
      ],
      running: { orders: 1, left: 1 },
    });
  });

  it('claims nothing for a week nothing was added to, until the user says so', () => {
    const late = { ...goal, from: day('2026-12-14') };
    const unknown = goalState(late, [], [], TODAY);
    expect(unknown).toMatchObject({ saved: 0, counted: 0, kept: 0 });
    expect(unknown.past).toEqual([{ start: day('2026-12-14'), orders: null }]);
    const said = goalState(late, [], [day('2026-12-14')], TODAY);
    expect(said).toMatchObject({ saved: 3 * 41300, counted: 1, kept: 1 });
  });

  it('believes an order more than what was said', () => {
    const late = { ...goal, from: day('2026-12-14') };
    const state = goalState(late, on('2026-12-16'), [day('2026-12-14')], TODAY);
    expect(state.past).toEqual([{ start: day('2026-12-14'), orders: 1 }]);
  });

  it('takes a month for empty only when all its weeks were', () => {
    const monthly: Goal = { ...goal, unit: 'month', from: day('2026-12-01') };
    const weeks = ['2026-12-07', '2026-12-14', '2026-12-21', '2026-12-28'].map(day);
    const today = day('2027-01-05');
    expect(goalState(monthly, [], weeks.slice(1), today).counted).toBe(0);
    expect(goalState(monthly, [], weeks, today).counted).toBe(1);
  });

  it('has nothing to show before the first week is over, and says when it is past the goal', () => {
    const fresh = { ...goal, from: day('2026-12-21') };
    const orders = on('2026-12-21', '2026-12-22', '2026-12-23');
    expect(goalState(fresh, orders, [], TODAY)).toEqual({
      saved: 0,
      counted: 0,
      kept: 0,
      past: [],
      running: { orders: 3, left: -1 },
    });
  });
});
