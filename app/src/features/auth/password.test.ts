import { passwordRules } from './password';

const EMAIL = 'ravi.kumar@example.com';
const hard = (password: string) => passwordRules(password, EMAIL).hardToGuess;

it('wants 8 characters or more, counted as the reader sees them', () => {
  expect(passwordRules('biryani', EMAIL).long).toBe(false);
  expect(passwordRules('biryani!', EMAIL).long).toBe(true);
  expect(passwordRules('🍛🍛🍛🍛', EMAIL).long).toBe(false);
});

it.each([
  'password',
  'Password123',
  'P@ssw0rd',
  'qwertyuiop',
  'iloveyou!',
  'spendish2026',
  '12345678',
  '87654321',
  'abcdefgh',
  'aaaaaaaa',
  '        ',
  'ravi.kumar',
  'Ravi.Kumar1',
  EMAIL,
])('says that %p is easy to guess', (password) => expect(hard(password)).toBe(false));

it.each(['plates-and-bowls', 'Tuesday paneer 9', 'xk29dmq7'])('lets %p pass', (password) =>
  expect(hard(password)).toBe(true),
);

it('says nothing good of an empty field', () => {
  expect(passwordRules('', EMAIL)).toEqual({ long: false, hardToGuess: false });
});
