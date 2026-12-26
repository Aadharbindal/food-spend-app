import { appGate } from './appGate';

beforeEach(() => appGate.reset());

describe('appGate', () => {
  it('asks once for requests that wait together and answers them all', async () => {
    const changed = jest.fn();
    const stop = appGate.subscribe(changed);
    const waiting = [appGate.requireConsent(), appGate.requireConsent()];
    expect(changed).toHaveBeenCalledTimes(1);
    expect(appGate.read().consentRequired).toBe(true);

    appGate.consentGiven();
    await expect(Promise.all(waiting)).resolves.toEqual([true, true]);
    expect(appGate.read().consentRequired).toBe(false);
    stop();
  });

  it('turns waiting requests away when the user leaves', async () => {
    const waiting = appGate.requireConsent();
    appGate.dropConsent();
    await expect(waiting).resolves.toBe(false);
    expect(appGate.read().consentRequired).toBe(false);
  });

  it('turns requests away, waiting or new, once an update is required', async () => {
    const waiting = appGate.requireConsent();
    appGate.requireUpdate();
    await expect(waiting).resolves.toBe(false);
    await expect(appGate.requireConsent()).resolves.toBe(false);
    // Nothing takes the update screen away again.
    appGate.consentGiven();
    expect(appGate.read().updateRequired).toBe(true);
  });
});
