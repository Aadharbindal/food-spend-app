/**
 * Whose files are they, when adding them takes a while? A picker stays open, a share is copied and
 * read, and meanwhile somebody may sign out and somebody else sign in. Whoever adds files takes the
 * `currentMoment()` before anything else, and asks `ownerSince` it before each file is kept.
 */

/** A point in the history of who was signed in. Opaque: only `ownerSince` reads it. */
export type Moment = {
  readonly user: string | null;
  /** The user signed out: what was theirs goes. */
  readonly signedOut: boolean;
  next: Moment | null;
};

let latest: Moment = { user: null, signedOut: false, next: null };

export const currentMoment = (): Moment => latest;

/** `signedOut`: by "Sign out", not because the session ended by itself. */
export function userChanged(user: string | null, signedOut = false): void {
  const moment: Moment = { user, signedOut, next: null };
  latest.next = moment;
  latest = moment;
}

/**
 * Who owns what was started at `since`: the user of that time, also after their session has ended by
 * itself; when nobody was signed in, the first one who signed in after it, or still nobody (`owner`
 * null). Null when that user has signed out or another one has taken over: it must not be kept.
 */
export function ownerSince(since: Moment): { owner: string | null } | null {
  let owner = since.user;
  for (let { next } = since; next !== null; { next } = next) {
    if (next.signedOut) return null;
    if (next.user === null) continue;
    if (owner !== null && owner !== next.user) return null;
    owner = next.user;
  }
  return { owner };
}
