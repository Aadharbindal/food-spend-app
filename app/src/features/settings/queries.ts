/** What Settings shows about the account. */
import { useQuery } from '@tanstack/react-query';

import { ORDERS_QUERY_KEY, readFailed } from '@/features/orders/queries';
import { storedAccount, supabase } from '@/lib/supabase';

export const ACCOUNT_QUERY_KEY = ['account'];

/** The account signed in on this phone. Read from the phone, so also without a connection. */
export function useAccount() {
  return useQuery({ queryKey: ACCOUNT_QUERY_KEY, queryFn: storedAccount });
}

export type AccountCounts = {
  orders: number;
  invoices: number;
  /** Invoice PDFs we still have: stored once and not deleted since. */
  pdfs: number;
};

type CountResult = { count: number | null; error: unknown; status: number };

async function countOf(read: PromiseLike<CountResult>): Promise<number> {
  const { count, error, status } = await read;
  if (error !== null || count === null) throw await readFailed(status);
  return count;
}

const COUNT_ONLY = { count: 'exact', head: true } as const;

export async function fetchCounts(): Promise<AccountCounts> {
  const invoices = () => supabase.from('invoices').select('id', COUNT_ONLY);
  const [orders, all, pdfs] = await Promise.all([
    countOf(supabase.from('orders').select('id', COUNT_ONLY)),
    countOf(invoices()),
    // An invoice without an expiry never had a PDF stored.
    countOf(
      invoices()
        .eq('file_kind', 'pdf')
        .not('pdf_expires_at', 'is', null)
        .is('pdf_deleted_at', null),
    ),
  ]);
  return { orders, invoices: all, pdfs };
}

/** Under the orders' key: what changes the orders changes these too. */
export function useAccountCounts() {
  return useQuery({ queryKey: [...ORDERS_QUERY_KEY, 'counts'], queryFn: fetchCounts });
}
