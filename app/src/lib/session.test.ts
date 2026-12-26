import { beginSignIn, endSession, signedInUserId, signInCalledOff } from './session';

/** The session on the phone, and the client's sign-out, which a test finishes by hand. */
const mockPhone = { userId: null as string | null, removed: 0 };
let mockFinish = () => undefined as void;
/** A sign-in with nothing to send, which waits for a sign-out under way. */
const signOutFinished = () => beginSignIn()(() => Promise.resolve());
const mockSignOut = jest.fn();
jest.mock('./supabase', () => ({
  storedUserId: () => Promise.resolve(mockPhone.userId),
  forgetStoredSession: () => {
    mockPhone.userId = null;
    mockPhone.removed += 1;
    return Promise.resolve();
  },
  supabase: { auth: { signOut: (options: unknown) => mockSignOut(options) } },
}));

beforeEach(() => {
  jest.useFakeTimers();
  Object.assign(mockPhone, { userId: 'user-a', removed: 0 });
  mockSignOut.mockReset().mockImplementation(
    () =>
      new Promise((resolve) => {
        mockFinish = () => {
          mockPhone.userId = null;
          resolve({ error: null });
        };
      }),
  );
});
afterEach(async () => {
  mockFinish();
  await signOutFinished();
  jest.useRealTimers();
});

it('ends the session of this phone only', async () => {
  const ended = endSession('user-a');
  mockFinish();
  await ended;
  expect(mockSignOut).toHaveBeenCalledWith({ scope: 'local' });
  expect(await signedInUserId()).toBeNull();
});

it('counts the user as gone at once, though the client is still busy', async () => {
  expect(await signedInUserId()).toBe('user-a');
  void endSession('user-a');
  expect(await signedInUserId()).toBeNull();
});

it('takes the session off the phone itself when the client takes too long', async () => {
  const ended = endSession('user-a');
  await jest.advanceTimersByTimeAsync(1_900);
  expect(mockPhone.removed).toBe(0);
  await jest.advanceTimersByTimeAsync(100);
  await ended;
  expect(mockPhone.userId).toBeNull();
});

it('a new sign-in waits for a late sign-out, which so cannot remove its session', async () => {
  void endSession('user-a');
  await jest.advanceTimersByTimeAsync(5_000);
  const signIn = signOutFinished().then(() => (mockPhone.userId = 'user-b'));
  await jest.advanceTimersByTimeAsync(5_000);
  expect(mockPhone.userId).toBeNull();
  mockFinish();
  await signIn;
  await jest.advanceTimersByTimeAsync(0);
  expect(await signedInUserId()).toBe('user-b');
});

it('counts the same user as here again once they have signed in after it', async () => {
  void endSession('user-a');
  mockFinish();
  await signOutFinished();
  mockPhone.userId = 'user-a';
  expect(await signedInUserId()).toBe('user-a');
});

it('ends the session also when the client fails', async () => {
  mockSignOut.mockRejectedValue(new Error('lock'));
  await endSession('user-a');
  expect(mockPhone.userId).toBeNull();
});

it('lets a sign-in through when nobody is signing out', async () => {
  await expect(signOutFinished()).resolves.toBeUndefined();
});

it('sends no sign-in that began before a sign-out', async () => {
  const send = beginSignIn();
  void endSession('user-a');
  mockFinish();
  const request = jest.fn(() => Promise.resolve());
  await expect(send(request)).rejects.toThrow('signed out');
  expect(request).not.toHaveBeenCalled();
});

it('ends the session of a sign-in whose answer comes after a sign-out', async () => {
  let answer = () => undefined as void;
  const signIn = beginSignIn()(
    () =>
      new Promise<void>((resolve) => {
        answer = () => {
          mockPhone.userId = 'user-a';
          resolve();
        };
      }),
  );
  const refused = expect(signIn).rejects.toThrow('signed out');
  await jest.advanceTimersByTimeAsync(0);
  expect(signInCalledOff()).toBe(false);
  const ended = endSession('user-a');
  mockFinish();
  await jest.advanceTimersByTimeAsync(0);
  expect(signInCalledOff()).toBe(true);

  answer();
  await refused;
  await jest.advanceTimersByTimeAsync(0);
  expect(mockSignOut).toHaveBeenCalledTimes(2);
  // Not the user again, though their session is still on the phone.
  expect(mockPhone.userId).toBe('user-a');
  expect(await signedInUserId()).toBeNull();
  mockFinish();
  await ended;
  expect(mockPhone.userId).toBeNull();
  expect(signInCalledOff()).toBe(false);
});

it('sends a new sign-in only once the one called off, and its session, are ended', async () => {
  let answer = () => undefined as void;
  const calledOff = beginSignIn()(() => new Promise<void>((resolve) => (answer = resolve)));
  await jest.advanceTimersByTimeAsync(0);
  void endSession('user-a');
  mockFinish();

  const request = jest.fn(() => Promise.resolve());
  const next = beginSignIn()(request);
  await jest.advanceTimersByTimeAsync(0);
  expect(mockSignOut).toHaveBeenCalledTimes(1); // the second waits for the answer
  expect(request).not.toHaveBeenCalled();

  answer();
  await expect(calledOff).rejects.toThrow('signed out');
  await jest.advanceTimersByTimeAsync(0);
  expect(request).not.toHaveBeenCalled();
  mockFinish();
  await next;
  expect(request).toHaveBeenCalledTimes(1);
});
