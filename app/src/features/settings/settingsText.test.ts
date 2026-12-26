import { signedInWith, whatGoes } from './settingsText';

it('names what goes with its numbers, or in general while they are not known', () => {
  expect(whatGoes({ orders: 1, invoices: 2, pdfs: 0 })).toMatch(
    /^1 order, 2 invoices, 0 PDFs, your corrections/,
  );
  expect(whatGoes(undefined)).toMatch(/^Your orders, invoices and PDFs, your corrections/);
});

it('says how the user signed in', () => {
  expect(signedInWith('google')).toBe('Signed in with Google');
  expect(signedInWith('email')).toBe('Signed in with a code by email');
});
