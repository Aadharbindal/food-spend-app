import { indiaDayNumber } from '@/lib/format';

import { dayMonth, goalText, runningText, spanText } from './goalText';

const day = (date: string) => indiaDayNumber(Date.parse(`${date}T12:00:00+05:30`));

it('writes a goal', () => {
  expect(goalText({ target: 2, unit: 'week' })).toBe('2 orders a week');
  expect(goalText({ target: 0, unit: 'month' })).toBe('no orders a month');
});

it('writes how the running week stands', () => {
  expect(runningText({ orders: 0, left: 2 })).toBe('No orders so far, 2 left');
  expect(runningText({ orders: 1, left: 1 })).toBe('1 order so far, 1 left');
  expect(runningText({ orders: 3, left: -1 })).toBe('3 orders so far, 1 over your goal');
});

it('writes days', () => {
  expect(dayMonth(day('2026-11-23'))).toBe('23 Nov');
  expect(spanText(day('2026-12-14'), day('2026-12-20'))).toBe('14 to 20 December');
  expect(spanText(day('2026-12-28'), day('2027-01-03'))).toBe('28 December to 3 January');
});
