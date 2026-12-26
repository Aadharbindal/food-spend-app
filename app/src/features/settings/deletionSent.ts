/**
 * Whose account may be gone without this phone knowing. A deletion ends the user's sessions, so the
 * phone can hear of that first, or of nothing else when the API's answer is lost.
 */
let sentFor: string | null = null;

/** The deletion of this user's account goes out now. Returns how to take that back: it was refused. */
export function deletionSent(userId: string): () => void {
  const earlier = sentFor;
  sentFor = userId;
  // An earlier one whose answer was lost may still have gone through.
  return () => {
    sentFor = earlier;
  };
}

/** The account is known to be there. */
export function notDeleted(): void {
  sentFor = null;
}

export const mayBeDeleted = (userId: string): boolean => sentFor === userId;
