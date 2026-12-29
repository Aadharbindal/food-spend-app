/**
 * The address typed on one of the sign-up and log-in screens, for the next one to start with. In
 * memory only, and gone once somebody has signed in.
 */
let typed = '';

export const typedEmail = {
  read: (): string => typed,
  keep: (email: string): void => void (typed = email),
  forget: (): void => void (typed = ''),
};
