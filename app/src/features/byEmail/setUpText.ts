/** The words of setting up orders by email. Gmail's own names as seen on a computer, January 2027. */

/** Finds the order emails and nothing else, in Gmail's search box. */
export const GMAIL_SEARCH = 'from:(swiggy.in OR toingit.com) subject:"order was delivered"';

export const STEPS = {
  add: {
    title: 'Add your address in Gmail',
    body: 'On a computer, open Gmail’s settings, then “See all settings” and “Forwarding and POP/IMAP”. Press “Add a forwarding address” and enter this one:',
  },
  confirm: {
    title: 'Confirm it',
    body: 'Gmail asks this address whether you may forward to it. The question comes here; leave “Disable forwarding” chosen in Gmail.',
  },
  filter: {
    title: 'Forward only order emails',
    body: 'Paste this into Gmail’s search box and press Enter. Then press the filter icon in the box, “Create filter”, tick “Forward it to” and choose your address.',
  },
} as const;

/** Everything needed at the computer, in one message to oneself. */
export function messageToComputer(address: string): string {
  const { add, confirm, filter } = STEPS;
  return [
    'Spendish: orders by email',
    `1. ${add.title}. ${add.body}`,
    address,
    `2. ${confirm.title} in the app on your phone. Leave “Disable forwarding” chosen in Gmail.`,
    `3. ${filter.title}. ${filter.body}`,
    GMAIL_SEARCH,
    'Keep the address to yourself: it belongs to your account.',
  ].join('\n\n');
}
