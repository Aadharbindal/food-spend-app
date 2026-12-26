/** Lets a test hold a step open, and do something in the middle of it. */
export type Gate = { shut: Promise<void>; open: () => void };

export function gate(): Gate {
  let open: () => void = () => undefined;
  const shut = new Promise<void>((resolve) => {
    open = resolve;
  });
  return { shut, open };
}

/** Lets everything that waits for no timer and no gate finish. */
export async function settlePromises(turns = 20): Promise<void> {
  for (let turn = 0; turn < turns; turn += 1) {
    await new Promise<void>((done) => setImmediate(done));
  }
}
