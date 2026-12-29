/**
 * Money, date and percent formatting for display.
 *
 * Money stays integer paise until this module turns it into text: only integer arithmetic is
 * used on it, so no float rounding can creep in. Dates are shown in India time. Asia/Kolkata is
 * a fixed UTC+05:30 with no daylight saving, so the offset is applied directly instead of
 * depending on the runtime's time-zone data.
 */

import { amountsHidden } from './amountsHidden';

const RUPEE = '₹';
/** U+2212 MINUS SIGN: the typographic minus the design uses, not the hyphen. */
const MINUS = '−';
const PAISE_PER_RUPEE = 100;
/** Always the same, so that it does not even say how large the amount is. */
const HIDDEN = `${RUPEE}••••`;

const IST_OFFSET_MS = (5 * 60 + 30) * 60 * 1000;
const MONTHS = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
];
/** Every month's short name is its first three letters. */
const SHORT_NAME = 3;
/** An ISO 8601 timestamp that names its time zone (`Z` or `±hh:mm`), as Postgres timestamptz does. */
const ISO_WITH_ZONE =
  /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(?:Z|([+-])(\d{2}):(\d{2}))$/;

export type DatePrecision = 'date' | 'minute';
/** `with-year`: a page about one order; `no-year`: rows that stand near their month. */
export type DateStyle = 'no-year' | 'with-year';

/**
 * The instant shifted to India wall time: read it with the `getUTC*` methods (year, month, day,
 * hours) so the device's own time zone never applies.
 */
export function toIndiaClock(instant: number): Date {
  return new Date(instant + IST_OFFSET_MS);
}

/** The inverse of `toIndiaClock`: India wall time (built with `Date.UTC`) back to the instant. */
export function fromIndiaClock(wallClock: number): Date {
  return new Date(wallClock - IST_OFFSET_MS);
}

const DAY_MS = 24 * 60 * 60 * 1000;

/** The calendar day in India of an instant, counted from a fixed one: two of them can be compared. */
export function indiaDayNumber(instant: number): number {
  return Math.floor(toIndiaClock(instant).getTime() / DAY_MS);
}

/** When the next day starts in India (epoch ms). */
export function nextIndiaMidnight(now: number): number {
  const india = toIndiaClock(now);
  return fromIndiaClock(
    Date.UTC(india.getUTCFullYear(), india.getUTCMonth(), india.getUTCDate() + 1),
  ).getTime();
}

/**
 * Formats integer paise as rupees with Indian digit grouping: `₹1,24,500`, `₹486.50`, `−₹40`.
 * Paise are shown only when they are not zero. `₹••••` while the user hides amounts.
 */
export function formatMoney(paise: number): string {
  const amount = writeMoney(paise);
  return amountsHidden.read() ? HIDDEN : amount;
}

/** `formatMoney` also while amounts are hidden: only for one that is being set, or shared on purpose. */
export function writeMoney(paise: number): string {
  if (!Number.isSafeInteger(paise)) {
    throw new RangeError('An amount is a whole number of paise');
  }
  const negative = paise < 0;
  const magnitude = Math.abs(paise);
  const paisePart = magnitude % PAISE_PER_RUPEE;
  const rupees = (magnitude - paisePart) / PAISE_PER_RUPEE; // exact: a multiple of 100
  const fraction = paisePart === 0 ? '' : `.${String(paisePart).padStart(2, '0')}`;
  return `${negative ? MINUS : ''}${RUPEE}${groupIndian(String(rupees))}${fraction}`;
}

const LAKH = 10000000; // paise
const THOUSAND = 100000; // paise

/** An amount where there is little room: `₹972`, `₹7.2k`, `₹1.2L`. */
export function formatMoneyShort(paise: number): string {
  if (amountsHidden.read() || paise < THOUSAND) return formatRupees(paise);
  // 99,950 and up would read ₹100k.
  const [unit, name] = paise >= LAKH - THOUSAND / 20 ? [LAKH, 'L'] : [THOUSAND, 'k'];
  return `${RUPEE}${Number((paise / unit).toFixed(1))}${name}`;
}

/** An average or an estimate in whole rupees: paise say nothing there. */
export function formatRupees(paise: number): string {
  return formatMoney(wholeRupees(paise));
}

/** `formatRupees` also while amounts are hidden: see `writeMoney`. */
export function writeRupees(paise: number): string {
  return writeMoney(wholeRupees(paise));
}

const wholeRupees = (paise: number): number =>
  Math.round(paise / PAISE_PER_RUPEE) * PAISE_PER_RUPEE;

const TYPED_AMOUNT = /^(\d+)(?:\.(\d{1,2}))?$/;

/**
 * What someone typed as rupees (`1,24,500` or `98.5`) in integer paise, or null when it is not an
 * amount. Read digit by digit, never through a float.
 */
export function parseMoney(text: string): number | null {
  const match = TYPED_AMOUNT.exec(text.replace(/[\s,₹]/g, ''));
  if (!match) return null;
  const paise = Number(match[1]) * PAISE_PER_RUPEE + Number((match[2] ?? '').padEnd(2, '0'));
  return Number.isSafeInteger(paise) ? paise : null;
}

/** `12345678` -> `1,23,45,678`: the last three digits, then groups of two. */
function groupIndian(digits: string): string {
  if (digits.length <= 3) return digits;
  const lastThree = digits.slice(-3);
  const head = digits.slice(0, -3);
  const pairs: string[] = [];
  for (let end = head.length; end > 0; end -= 2) {
    pairs.unshift(head.slice(Math.max(0, end - 2), end));
  }
  return `${pairs.join(',')},${lastThree}`;
}

/**
 * The instant (epoch ms) of a server time, an ISO timestamp with a time zone, to the second.
 * Throws a `RangeError` for anything else. For every time the server sends, never `Date.parse`:
 * JavaScript engines differ on Postgres's microseconds, and some take 30 February for 2 March.
 * Read digit by digit.
 */
export function parseInstant(iso: string): number {
  const match = ISO_WITH_ZONE.exec(iso);
  if (!match) throw notAnInstant();
  const [year = 0, month = 0, day = 0, hour = 0, minute = 0, second = 0] = match
    .slice(1, 7)
    .map((digits) => Number(digits ?? 0));
  const wallClock = Date.UTC(year, month - 1, day, hour, minute, second);
  const read = new Date(wallClock);
  const exists =
    read.getUTCMonth() === month - 1 &&
    read.getUTCDate() === day &&
    read.getUTCHours() === hour &&
    read.getUTCMinutes() === minute;
  if (!exists) throw notAnInstant();
  const offset = (Number(match[8] ?? 0) * 60 + Number(match[9] ?? 0)) * 60 * 1000;
  return match[7] === '-' ? wallClock + offset : wallClock - offset;
}

const notAnInstant = () => new RangeError('Expected an ISO timestamp with a time zone');

/**
 * Formats a timestamp in India time: `18 Dec` (precision `date`) or `18 Dec · 9:12 PM`
 * (precision `minute`), with the year after the month if asked for. The input must carry its time
 * zone, so it is never read as device time.
 */
export function formatDate(
  iso: string,
  precision: DatePrecision,
  style: DateStyle = 'no-year',
): string {
  const india = toIndiaClock(parseInstant(iso));
  const year = style === 'with-year' ? ` ${india.getUTCFullYear()}` : '';
  const day = `${india.getUTCDate()} ${monthName(india.getUTCMonth()).slice(0, SHORT_NAME)}${year}`;
  if (precision === 'date') return day;

  const hours24 = india.getUTCHours();
  const hours12 = hours24 % 12 === 0 ? 12 : hours24 % 12;
  const minutes = String(india.getUTCMinutes()).padStart(2, '0');
  return `${day} · ${hours12}:${minutes} ${hours24 < 12 ? 'AM' : 'PM'}`;
}

/** `month` is 0-11, as `Date` counts months. */
function monthName(month: number): string {
  return MONTHS[month] as string;
}

const MONTH_KEY = /^(\d{4})-(0[1-9]|1[0-2])$/;

/** A `YYYY-MM` month key (as `Summary.months`) as numbers; `month` is 1-12. Throws otherwise. */
export function parseMonth(key: string): { year: number; month: number } {
  const match = MONTH_KEY.exec(key);
  if (!match) throw new RangeError(`Expected a YYYY-MM month: ${key}`);
  return { year: Number(match[1]), month: Number(match[2]) };
}

/** The short name of a `YYYY-MM` month, as the chart labels it: `2026-12` -> `Dec`. */
export function formatMonthShort(key: string): string {
  return formatMonthLong(key).slice(0, SHORT_NAME);
}

/** The full name of a `YYYY-MM` month: `2026-12` -> `December`. */
export function formatMonthLong(key: string): string {
  return monthName(parseMonth(key).month - 1);
}

/** `1 order`, `62 orders`; `many` when the plural is not `one` with an s. */
export function formatCount(count: number, one: string, many = `${one}s`): string {
  return `${count} ${count === 1 ? one : many}`;
}

/** Formats a ratio as a whole percent: `0.111` -> `11%`, `-0.25` -> `−25%`. */
export function formatPercent(ratio: number): string {
  if (!Number.isFinite(ratio)) {
    throw new RangeError('formatPercent expects a finite ratio');
  }
  // Halves round up: 0.5% is 1%, and −0.5% is 0%.
  const percent = Math.round(ratio * 100);
  // Math.round(-0.4) is -0: show it as plain 0%.
  return percent < 0 ? `${MINUS}${-percent}%` : `${Math.abs(percent)}%`;
}
