import { currentMoment, ownerSince, userChanged } from './queueOwner';

beforeEach(() => userChanged(null, true));

it('is the user of that time, while they are there', () => {
  userChanged('user-a');
  const since = currentMoment();
  expect(ownerSince(since)).toEqual({ owner: 'user-a' });
});

it('is still nobody, then the first one who signs in', () => {
  const since = currentMoment();
  expect(ownerSince(since)).toEqual({ owner: null });
  userChanged('user-a');
  expect(ownerSince(since)).toEqual({ owner: 'user-a' });
  userChanged('user-b');
  expect(ownerSince(since)).toBeNull();
});

it('stays theirs when the session ends by itself, until another user comes', () => {
  userChanged('user-a');
  const since = currentMoment();
  userChanged(null);
  expect(ownerSince(since)).toEqual({ owner: 'user-a' });
  userChanged('user-a');
  expect(ownerSince(since)).toEqual({ owner: 'user-a' });
  userChanged(null);
  userChanged('user-b');
  expect(ownerSince(since)).toBeNull();
  // Coming back does not undo it.
  userChanged('user-a');
  expect(ownerSince(since)).toBeNull();
});

it('is over with a sign-out, also for the same user again', () => {
  userChanged('user-a');
  const since = currentMoment();
  userChanged(null, true);
  expect(ownerSince(since)).toBeNull();
  userChanged('user-a');
  expect(ownerSince(since)).toBeNull();
  expect(ownerSince(currentMoment())).toEqual({ owner: 'user-a' });
});
