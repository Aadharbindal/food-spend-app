/**
 * A stand-in for `@/lib/supabase` in tests of the auth gate and the sign-in screens: an auth
 * client that emits the events the real one does, the one profile read the gate makes, and no rows
 * for what Home reads. Use it from a test file's own factory:
 * `jest.mock('@/lib/supabase', () => jest.requireActual('.../fakeSupabase').supabaseModule)`.
 */
import { AuthApiError } from '@supabase/supabase-js';

import { secureItems } from './fakeSecureStore';

type FakeSession = {
  access_token: string;
  user: { id: string; user_metadata: { password_set: boolean } };
};
type Listener = (event: string, session: FakeSession | null) => void;
type ProfileResult = { data: unknown; error: unknown; status: number };

/** What Home reads: nobody in these tests has orders. */
const EMPTY_TABLES = ['orders', 'order_items', 'order_charges'];

/** Where `profileName` keeps the name. */
export const NAME_KEY = 'spendish-name';

const listeners = new Set<Listener>();
/** The client's own start: a session read and `INITIAL_SESSION` wait for it, as in the real one. */
let started = Promise.resolve();

export const fake = {
  session: null as FakeSession | null,
  /** The user of a stored session that could not be refreshed (a start without a connection). */
  storedUserId: null as string | null,
  /** How the account was made. */
  provider: 'email',
  /** Whether the account has a password, and how old it is (ms). */
  hasPassword: true,
  accountAge: 86_400_000,
  /** What Settings counts, or a failed read. */
  counts: { orders: 0, invoices: 0, pdfs: 0 } as Record<string, number> | 'offline',
  profile: { data: null, error: null, status: 200 } as ProfileResult,
  /** How many profile reads fail before one is answered. */
  profileFailures: 0,
  profileReads: 0,
  orderReads: 0,
  /** Whether the user has already been asked what to call them. */
  nameAsked: true,
  signInWithOtp: jest.fn(),
  verifyOtp: jest.fn(),
  signInWithIdToken: jest.fn(),
  signInWithPassword: jest.fn(),
  updateUser: jest.fn(),
  signOut: jest.fn(),
  getUser: jest.fn(),

  /** A new phone: nobody signed in, nothing kept in secure storage. */
  reset(): void {
    secureItems.clear();
    listeners.clear();
    started = Promise.resolve();
    fake.session = null;
    fake.storedUserId = null;
    fake.provider = 'email';
    fake.nameAsked = true;
    fake.hasPassword = true;
    fake.accountAge = 86_400_000;
    fake.counts = { orders: 0, invoices: 0, pdfs: 0 };
    fake.profile = { data: null, error: null, status: 200 };
    fake.profileFailures = 0;
    fake.profileReads = 0;
    fake.orderReads = 0;
    fake.signInWithOtp.mockReset().mockResolvedValue({ data: {}, error: null });
    fake.verifyOtp.mockReset().mockResolvedValue({ data: {}, error: null });
    fake.signInWithIdToken.mockReset().mockResolvedValue({ data: {}, error: null });
    fake.signInWithPassword.mockReset().mockResolvedValue({ data: {}, error: null });
    fake.updateUser.mockReset().mockImplementation(() => {
      fake.hasPassword = true;
      return Promise.resolve({ data: {}, error: null });
    });
    fake.getUser
      .mockReset()
      .mockImplementation(() =>
        Promise.resolve({ data: { user: fake.session?.user ?? null }, error: null }),
      );
    fake.signOut.mockReset().mockImplementation(() => {
      fake.endSession();
      return Promise.resolve({ error: null });
    });
  },
  /** A session as the client holds it, without an event: the state before a cold start. */
  restoreSession(userId: string): void {
    keepName(userId);
    fake.session = {
      access_token: `token-${userId}`,
      user: { id: userId, user_metadata: { password_set: fake.hasPassword } },
    };
  },
  /** The phone keeps a session that the client has not been able to refresh yet. */
  restoreOldSession(userId: string): void {
    keepName(userId);
    fake.storedUserId = userId;
  },
  /** The client is still trying to refresh an old token. The returned function ends that. */
  slowStart(): () => void {
    let finish = () => undefined as void;
    started = new Promise((resolve) => (finish = resolve));
    return finish;
  },
  signIn(userId: string): void {
    fake.restoreSession(userId);
    listeners.forEach((listener) => listener('SIGNED_IN', fake.session));
  },
  endSession(): void {
    fake.session = null;
    fake.storedUserId = null;
    listeners.forEach((listener) => listener('SIGNED_OUT', null));
  },
  /** The account is deleted, though the client still holds its session. */
  accountGone(): void {
    fake.getUser.mockResolvedValue({
      data: { user: null },
      error: new AuthApiError('no', 403, 'user_not_found'),
    });
  },
  /** The client renews a token it was still working on. */
  refreshToken(userId: string): void {
    fake.restoreSession(userId);
    listeners.forEach((listener) => listener('TOKEN_REFRESHED', fake.session));
  },
  acceptedVersion(version: string): void {
    fake.profile = { data: { consent_version: version }, error: null, status: 200 };
  },
};

/**
 * What a read of a table gives. As in supabase-js it first waits for the client's token; without
 * one it is sent all the same, and the API refuses it.
 */
async function answer(result: ProfileResult): Promise<ProfileResult> {
  await started;
  if (fake.session !== null || result.status === 0) return result;
  return { data: null, error: { message: 'permission denied' }, status: 401 };
}

/** A list query that finds nothing. */
function emptyRead(table: string) {
  const builder = {
    select: () => builder,
    not: () => builder,
    order: () => builder,
    limit: () => builder,
    range: () => {
      if (table === 'orders') fake.orderReads += 1;
      return answer({ data: [], error: null, status: 200 });
    },
  };
  return builder;
}

/** A read of how many rows there are. `not` marks the read of the invoices with a PDF. */
function countRead(table: string) {
  let counted = table;
  const builder = {
    eq: () => builder,
    not: () => {
      counted = 'pdfs';
      return builder;
    },
    is: () => builder,
    then: (resolve: (result: unknown) => void) =>
      void started.then(() =>
        resolve(
          fake.counts === 'offline'
            ? { count: null, error: { message: 'failed' }, status: 0 }
            : { count: fake.counts[counted], error: null, status: 200 },
        ),
      ),
  };
  return builder;
}

function keepName(userId: string): void {
  if (fake.nameAsked) secureItems.set(NAME_KEY, JSON.stringify({ userId, name: 'Asha' }));
}

const storedUserId = () => Promise.resolve(fake.storedUserId ?? fake.session?.user.id ?? null);

const session = () => started.then(() => ({ data: { session: fake.session }, error: null }));

export const supabaseModule = {
  storedUserId,
  storedAccount: async () => {
    const id = await storedUserId();
    if (id === null) return null;
    const { provider, hasPassword, accountAge } = fake;
    const createdAt = Date.now() - accountAge;
    return { id, email: `${id}@example.com`, provider, createdAt, hasPassword };
  },
  hasPassword: (metadata?: { password_set?: unknown }) => metadata?.password_set === true,
  forgetStoredSession: () => {
    fake.session = null;
    fake.storedUserId = null;
    return Promise.resolve();
  },
  supabase: {
    auth: {
      getSession: session,
      refreshSession: session,
      signInWithOtp: (...args: unknown[]): unknown => fake.signInWithOtp(...args),
      verifyOtp: (...args: unknown[]): unknown => fake.verifyOtp(...args),
      signInWithIdToken: (...args: unknown[]): unknown => fake.signInWithIdToken(...args),
      signInWithPassword: (...args: unknown[]): unknown => fake.signInWithPassword(...args),
      updateUser: (...args: unknown[]): unknown => fake.updateUser(...args),
      signOut: (...args: unknown[]): unknown => fake.signOut(...args),
      getUser: (): unknown => fake.getUser(),
      onAuthStateChange: (listener: Listener) => {
        listeners.add(listener);
        void started.then(() => listener('INITIAL_SESSION', fake.session));
        return { data: { subscription: { unsubscribe: () => listeners.delete(listener) } } };
      },
    },
    from: (table: string) => {
      if (table === 'invoices') return { select: () => countRead(table) };
      if (EMPTY_TABLES.includes(table)) {
        const list = emptyRead(table);
        const select = (_columns: string, options?: { head?: boolean }) =>
          options?.head ? countRead(table) : list;
        return { ...list, select };
      }
      if (table !== 'profiles') throw new Error(`unexpected read of ${table}`);
      // As the real client is set up: a failed read is sent again only if the query asks for it.
      let retries = false;
      const read = async (): Promise<ProfileResult> => {
        fake.profileReads += 1;
        await started;
        if (fake.profileFailures === 0) return answer(fake.profile);
        fake.profileFailures -= 1;
        return retries ? read() : { data: null, error: { message: 'failed' }, status: 0 };
      };
      const builder = {
        select: () => builder,
        eq: () => builder,
        retry: (enabled: boolean) => {
          retries = enabled;
          return builder;
        },
        maybeSingle: read,
      };
      return builder;
    },
  },
};
