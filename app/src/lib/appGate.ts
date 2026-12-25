/**
 * What stands between the user and the app because the API said so: a consent to give (403
 * `consent_required`) or an update to install (426 `app_update_required`). `apiFetch` reports
 * both here, for every request alike; the auth gate (features/auth) reads it and shows the
 * screen.
 *
 * A request refused for want of consent waits in `requireConsent()` and is sent again once the
 * consent is recorded. All requests waiting at the same time wait for the same consent.
 */
export type Blocks = { consentRequired: boolean; updateRequired: boolean };

const OPEN: Blocks = { consentRequired: false, updateRequired: false };

let blocks = OPEN;
let waiting: ((agreed: boolean) => void)[] = [];
const listeners = new Set<() => void>();

function change(next: Blocks): void {
  blocks = next;
  listeners.forEach((listener) => listener());
}

function answerWaiting(agreed: boolean): void {
  const answered = waiting;
  waiting = [];
  answered.forEach((answer) => answer(agreed));
}

export const appGate = {
  read: (): Blocks => blocks,

  subscribe(listener: () => void): () => void {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },

  /** Asks for consent. True once it is recorded; false when it will not be (`dropConsent`). */
  requireConsent(): Promise<boolean> {
    if (blocks.updateRequired) return Promise.resolve(false);
    return new Promise((resolve) => {
      waiting.push(resolve);
      if (!blocks.consentRequired) change({ ...blocks, consentRequired: true });
    });
  },

  /** The API has recorded the consent: the waiting requests may go again. */
  consentGiven(): void {
    if (blocks.consentRequired) change({ ...blocks, consentRequired: false });
    answerWaiting(true);
  },

  /** The user left instead of agreeing: the waiting requests fail, never to be sent as another. */
  dropConsent(): void {
    if (blocks.consentRequired) change({ ...blocks, consentRequired: false });
    answerWaiting(false);
  },

  /** This version of the app is too old. Nothing but an update (so a new process) clears it. */
  requireUpdate(): void {
    if (!blocks.updateRequired) change({ ...blocks, updateRequired: true });
    answerWaiting(false);
  },

  /** Back to the start, for tests. */
  reset(): void {
    answerWaiting(false);
    change(OPEN);
  },
};
