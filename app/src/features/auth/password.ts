/**
 * What a new password has to be. The service checks the length too; the rest is ours, because its
 * own check against leaked passwords is not part of the free plan.
 */

/** `minimum_password_length` in supabase/config.jsonc. */
export const PASSWORD_MIN = 8;
/** The service takes no more (bcrypt). */
export const PASSWORD_MAX = 72;

export type PasswordRules = { long: boolean; hardToGuess: boolean };

/** The first things a guesser tries, without the digits and signs people put behind them. */
const COMMON = new Set(
  (
    'password passw passcode pass secret letmein welcome admin administrator login master ' +
    'qwerty qwertyui qwertyuiop asdfgh asdfghjk asdfghjkl zxcvbnm qazwsx qwer asdf zxcv ' +
    'iloveyou loveyou love lovely sweetheart darling princess sunshine monkey dragon football ' +
    'baseball superman batman pokemon starwars trustno abc abcd abcdef test testing changeme ' +
    'india indian bharat jaihind cricket sachin dhoni virat kohli krishna ganesh shivaji sairam ' +
    'jaishreeram omsairam mumbai delhi jaipur hello computer internet samsung google android ' +
    'spendish zomato swiggy biryani blinkit zepto'
  ).split(' '),
);
const LOOKALIKES: Record<string, string> = { '@': 'a', '0': 'o', '1': 'i', '3': 'e', $: 's' };

/** The words of a password with the digits and signs at its end taken off. */
const stem = (text: string): string => text.replace(/[^\p{L}]+$/u, '');
const plain = (text: string): string =>
  text.replace(/[@013$]/g, (sign) => LOOKALIKES[sign] ?? sign);

/** Every character is the one before it, or the next one up or down: aaaa, 1234, dcba. */
function isRun(text: string): boolean {
  const codes = Array.from(text, (character) => character.codePointAt(0) ?? 0);
  const steps = new Set(codes.slice(1).map((code, index) => code - (codes[index] ?? 0)));
  return steps.size === 1 && [-1, 0, 1].some((step) => steps.has(step));
}

export function passwordRules(password: string, email: string): PasswordRules {
  const typed = password.toLowerCase();
  const address = email.toLowerCase();
  const own = [address, address.split('@')[0]];
  const words = [typed, stem(typed), stem(plain(typed)), plain(stem(typed))];
  const easy = isRun(typed) || words.some((word) => COMMON.has(word) || own.includes(word));
  return {
    long: Array.from(password).length >= PASSWORD_MIN,
    hardToGuess: password !== '' && !easy,
  };
}
