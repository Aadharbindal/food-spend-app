import { WEEKS_AHEAD, weekNotices, type NoticeFacts } from './weekNotices';

/** At noon: on a computer that runs on UTC, the evening is already Monday in India. */
const SUNDAY = { weekday: 0, hour: 12, minute: 0 };
/** Wednesday, 16 December 2026, at noon on the phone. */
const NOW = new Date(2026, 11, 16, 12);
const ORDERS = [
  { id: 'a', ordered_at: '2026-12-15T12:00:00+05:30', grand_total: 41200 },
  { id: 'b', ordered_at: '2026-12-16T09:00:00+05:30', grand_total: 53600 },
  { id: 'before', ordered_at: '2026-12-10T12:00:00+05:30', grand_total: 99900 },
];
const facts = (more: Partial<NoticeFacts> = {}): NoticeFacts => ({
  orders: ORDERS,
  budgetLeft: 182000,
  amounts: false,
  ...more,
});
const first = (more?: Partial<NoticeFacts>, time = SUNDAY, now = NOW) =>
  weekNotices(time, facts(more), now)[0];

it('comes on that day each week, for eight weeks', () => {
  const notices = weekNotices(SUNDAY, facts(), NOW);
  expect(notices).toHaveLength(WEEKS_AHEAD);
  expect(notices[0]?.at).toEqual(new Date(2026, 11, 20, 12));
  expect(notices[1]?.at).toEqual(new Date(2026, 11, 27, 12));
  expect(notices.at(-1)?.at).toEqual(new Date(2027, 1, 7, 12));
});

it('waits for next week when today’s time is over', () => {
  const wednesday = { weekday: 3, hour: 12, minute: 0 };
  expect(first({}, wednesday)?.at).toEqual(new Date(2026, 11, 23, 12));
  expect(first({}, { ...wednesday, minute: 30 })?.at).toEqual(new Date(2026, 11, 16, 12, 30));
});

it('says how many orders were added, and no amount unless that is allowed', () => {
  expect(first()).toMatchObject({
    title: 'Your week is ready',
    body: '2 orders added so far. Is anything missing?',
  });
  expect(first({ amounts: true })?.title).toBe('₹948 this week, ₹1,820 left in December');
  expect(first({ amounts: true, budgetLeft: null })?.title).toBe('₹948 this week');
  expect(first({ amounts: true, budgetLeft: -100 })?.title).toBe('₹948 this week');
});

it('leaves the budget out when it comes in another month', () => {
  const now = new Date(2026, 11, 30, 12);
  const orders = [{ id: 'a', ordered_at: '2026-12-29T12:00:00+05:30', grand_total: 41200 }];
  expect(first({ orders, amounts: true }, SUNDAY, now)?.title).toBe('₹412 this week');
});

it('asks when nothing was added, and in the weeks nobody can know about', () => {
  expect(first({ orders: [], amounts: true })?.title).toBe('Did you order this week?');
  const later = weekNotices(SUNDAY, facts({ amounts: true }), NOW).slice(1);
  expect(new Set(later.map(({ title }) => title))).toEqual(new Set(['Did you order this week?']));
});

it('is about the last week when it comes before the weekend', () => {
  const thursday = { weekday: 4, hour: 9, minute: 0 };
  expect(first({ amounts: true, budgetLeft: null }, thursday)?.title).toBe('₹999 last week');
  expect(first({ orders: [] }, thursday)?.title).toBe('Did you order last week?');
});
