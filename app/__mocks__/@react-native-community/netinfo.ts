/**
 * Jest uses this in every test, as NetInfo's native half does not exist there: the phone is online
 * and nothing changes. `connection.test.ts` has a stand-in of its own.
 */
export const configure = () => undefined;
export const addEventListener = () => () => undefined;
