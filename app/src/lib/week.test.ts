import { indiaDayNumber } from './format';
import { weekOf, weekToShow } from './week';

const day = (date: string) => indiaDayNumber(Date.parse(`${date}T12:00:00+05:30`));
const MONDAY = day('2026-12-14');
const order = (id: string, ordered_at: string, grand_total: number) => ({
  id,
  ordered_at,
  grand_total,
});

it('shows the running week from Saturday on, and the last one before that', () => {
  expect(weekToShow(day('2026-12-19'))).toBe(MONDAY);
  expect(weekToShow(day('2026-12-20'))).toBe(MONDAY);
  expect(weekToShow(day('2026-12-21'))).toBe(MONDAY);
  expect(weekToShow(day('2026-12-25'))).toBe(MONDAY);
});

it('puts each order on its day in India, and leaves the other weeks out', () => {
  const week = weekOf(
    [
      order('before', '2026-12-13T18:29:59+00:00', 100),
      order('monday', '2026-12-13T18:30:00+00:00', 41200),
      order('friday', '2026-12-18T15:42:00+00:00', 30000),
      order('friday too', '2026-12-18T05:00:00+00:00', 23600),
      order('after', '2026-12-20T18:30:00+00:00', 100),
    ],
    MONDAY,
    day('2026-12-20'),
  );
  expect(week).toMatchObject({ orderCount: 3, total: 94800, daysWithout: 5 });
  expect(week.days[0]).toEqual({ day: MONDAY, total: 41200, orderIds: ['monday'] });
  expect(week.days[4]).toMatchObject({ total: 53600, orderIds: ['friday', 'friday too'] });
});

it('does not count a day still to come as one without an order', () => {
  expect(weekOf([], MONDAY, day('2026-12-19')).daysWithout).toBe(6);
});
