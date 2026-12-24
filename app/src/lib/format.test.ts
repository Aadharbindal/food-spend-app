import {
  formatDate,
  formatMoney,
  formatMonthShort,
  formatPercent,
  parseMonth,
  fromIndiaClock,
  toIndiaClock,
} from './format';

describe('formatMoney', () => {
  it('formats paise with Indian grouping', () => {
    expect(formatMoney(48650)).toBe('₹486.50');
    expect(formatMoney(12450000)).toBe('₹1,24,500');
    expect(formatMoney(-4000)).toBe('−₹40');
    expect(formatMoney(0)).toBe('₹0');
  });

  it('shows paise only when they are not zero, always as two digits', () => {
    expect(formatMoney(100)).toBe('₹1');
    expect(formatMoney(105)).toBe('₹1.05');
    expect(formatMoney(1)).toBe('₹0.01');
    expect(formatMoney(-1)).toBe('−₹0.01');
  });

  it('groups thousands, lakhs and crores the Indian way', () => {
    expect(formatMoney(99900)).toBe('₹999');
    expect(formatMoney(100000)).toBe('₹1,000');
    expect(formatMoney(10000000)).toBe('₹1,00,000');
    expect(formatMoney(1234567899)).toBe('₹1,23,45,678.99');
    expect(formatMoney(-12450000)).toBe('−₹1,24,500');
  });

  it('formats the largest safe integer exactly', () => {
    expect(formatMoney(Number.MAX_SAFE_INTEGER)).toBe('₹9,00,71,99,25,47,409.91');
  });

  it('treats negative zero as zero', () => {
    expect(formatMoney(-0)).toBe('₹0');
  });

  it.each([0.5, 1.25, NaN, Infinity, -Infinity, Number.MAX_SAFE_INTEGER + 1])(
    'refuses %p, which is not a whole number of paise',
    (value) => {
      expect(() => formatMoney(value)).toThrow(RangeError);
    },
  );
});

describe('toIndiaClock', () => {
  it('reads India wall time through the UTC getters', () => {
    // 20:00Z on 18 Dec is 01:30 on 19 Dec in India.
    const india = toIndiaClock(Date.parse('2026-12-18T20:00:00Z'));
    expect([india.getUTCFullYear(), india.getUTCMonth(), india.getUTCDate()]).toEqual([
      2026, 11, 19,
    ]);
    expect([india.getUTCHours(), india.getUTCMinutes()]).toEqual([1, 30]);
  });
});

describe('fromIndiaClock', () => {
  it('turns India wall time back into the instant', () => {
    // Midnight on 1 Jul in India is 18:30Z on 30 Jun.
    expect(fromIndiaClock(Date.UTC(2026, 6, 1)).toISOString()).toBe('2026-06-30T18:30:00.000Z');
    const instant = Date.parse('2026-12-18T20:00:00Z');
    expect(fromIndiaClock(toIndiaClock(instant).getTime()).getTime()).toBe(instant);
  });
});

describe('formatDate', () => {
  it('formats to the minute in Asia/Kolkata', () => {
    expect(formatDate('2026-12-18T15:42:00Z', 'minute')).toBe('18 Dec · 9:12 PM');
  });

  it('formats a date-precision timestamp as the day only', () => {
    expect(formatDate('2026-12-18T15:42:00Z', 'date')).toBe('18 Dec');
  });

  it('moves to the next day when UTC evening is past midnight in India', () => {
    expect(formatDate('2026-12-31T18:30:00Z', 'minute')).toBe('1 Jan · 12:00 AM');
    expect(formatDate('2026-12-31T18:29:59Z', 'minute')).toBe('31 Dec · 11:59 PM');
  });

  it('writes noon as 12 PM and keeps two-digit minutes', () => {
    expect(formatDate('2026-06-01T06:35:00Z', 'minute')).toBe('1 Jun · 12:05 PM');
  });

  it('honours an explicit offset in the input', () => {
    expect(formatDate('2026-12-18T21:12:00+05:30', 'minute')).toBe('18 Dec · 9:12 PM');
    expect(formatDate('2026-12-18T15:42:00.123456+00:00', 'minute')).toBe('18 Dec · 9:12 PM');
  });

  it.each(['', 'not a date', '2026-12-18T15:42:00', '2026-12-18', '2026-13-40T00:00:00Z'])(
    'refuses %p, which is not a timestamp with a time zone',
    (value) => {
      expect(() => formatDate(value, 'minute')).toThrow(RangeError);
    },
  );
});

describe('parseMonth', () => {
  it('reads a YYYY-MM key as numbers', () => {
    expect(parseMonth('2026-12')).toEqual({ year: 2026, month: 12 });
    expect(parseMonth('2027-01')).toEqual({ year: 2027, month: 1 });
  });

  it.each(['2026-13', '2026-00', '2026-1', 'Dec', '2026-12-01'])('rejects %s', (key) => {
    expect(() => parseMonth(key)).toThrow(RangeError);
  });
});

describe('formatMonthShort', () => {
  it('names a YYYY-MM month by its short name', () => {
    expect(formatMonthShort('2026-12')).toBe('Dec');
    expect(formatMonthShort('2027-01')).toBe('Jan');
  });

  it('rejects anything but YYYY-MM', () => {
    expect(() => formatMonthShort('2026-13')).toThrow(RangeError);
    expect(() => formatMonthShort('2026-1')).toThrow(RangeError);
  });
});

describe('formatPercent', () => {
  it('rounds a ratio to a whole percent', () => {
    expect(formatPercent(0.111)).toBe('11%');
    expect(formatPercent(0)).toBe('0%');
    expect(formatPercent(1)).toBe('100%');
    expect(formatPercent(0.005)).toBe('1%');
    expect(formatPercent(1.5)).toBe('150%');
  });

  it('writes a negative ratio with a minus sign', () => {
    expect(formatPercent(-0.25)).toBe('−25%');
    expect(formatPercent(-0.004)).toBe('0%');
  });

  it.each([NaN, Infinity, -Infinity])('refuses %p', (value) => {
    expect(() => formatPercent(value)).toThrow(RangeError);
  });
});
