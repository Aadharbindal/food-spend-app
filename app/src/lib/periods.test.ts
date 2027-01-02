import { indiaDayNumber } from './format';
import { dateOfDay, mondaysBetween, periodAfter, periodStart } from './periods';

const day = (date: string) => indiaDayNumber(Date.parse(`${date}T12:00:00+05:30`));

it('starts a week on Monday, across a new year too', () => {
  expect(periodStart('week', day('2026-12-14'))).toBe(day('2026-12-14'));
  expect(periodStart('week', day('2026-12-20'))).toBe(day('2026-12-14'));
  expect(periodStart('week', day('2027-01-02'))).toBe(day('2026-12-28'));
  expect(periodAfter('week', day('2026-12-28'))).toBe(day('2027-01-04'));
});

it('starts a month on the 1st, however long the months are', () => {
  expect(periodStart('month', day('2028-02-29'))).toBe(day('2028-02-01'));
  expect(periodAfter('month', day('2026-12-01'))).toBe(day('2027-01-01'));
  expect(periodAfter('month', day('2027-03-01'), -3)).toBe(day('2026-12-01'));
});

it('finds the Mondays of a span, its first day counted and its last one not', () => {
  const december = [day('2026-12-01'), day('2027-01-01')] as const;
  expect(mondaysBetween(...december).map((found) => dateOfDay(found).getUTCDate())).toEqual([
    7, 14, 21, 28,
  ]);
  expect(mondaysBetween(day('2026-12-14'), day('2026-12-21'))).toEqual([day('2026-12-14')]);
});
