import { daysLeft, needsCheck, pdfKept } from './sourceInvoice';

const NOW = new Date('2026-12-23T06:30:00Z');
const invoice = (status: string, held_until: string | null = null) => ({ status, held_until });

it('asks for a look only until the user corrected the bill', () => {
  const unsure = invoice('needs_review');
  expect(needsCheck(unsure, null)).toBe(true);
  expect(needsCheck(unsure, '2026-12-20T10:00:00Z')).toBe(false);
  expect(needsCheck(invoice('parsed'), null)).toBe(false);
  expect(needsCheck(null, null)).toBe(false);
});

it('counts the last day as one, and never below none', () => {
  expect(daysLeft('2026-12-23T07:00:00Z', NOW)).toBe(1);
  expect(daysLeft('2026-12-22T07:00:00Z', NOW)).toBe(0);
});

it('knows whether the PDF can still be opened, also a while after it was read', () => {
  expect(pdfKept(invoice('parsed', '2026-12-23T07:00:00Z'), NOW)).toBe(true);
  expect(pdfKept(invoice('parsed', '2026-12-23T06:00:00Z'), NOW)).toBe(false);
  expect(pdfKept(invoice('parsed'), NOW)).toBe(false);
  expect(pdfKept(null, NOW)).toBe(false);
});
