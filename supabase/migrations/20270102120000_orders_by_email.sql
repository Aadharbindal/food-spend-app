-- Orders by email (docs/superpowers/specs/2027-01-02-orders-by-email-design.md). Pinned by
-- supabase/tests/019_orders_by_email_test.sql, 001_grants_test.sql and 002_rls_test.sql.

-- What the stored file of an invoice is. An email goes the same way as a PDF (claimed, sealed, kept
-- for 30 days), but it is read by another reader and cannot be opened as a PDF.
create type public.file_kind as enum ('pdf', 'email');

alter table public.invoices add column file_kind public.file_kind not null default 'pdf';

comment on column public.invoices.file_kind is
  'What was sent in: a PDF, or an order email as it was sent (without the headers of its way here).';

-- The address an account gets its orders at: one for all accounts, told apart by a secret word. Only
-- the word's hash is kept, so a copy of the database does not let anybody send orders to an
-- account. At most one address an account: a new one replaces it.
create table public.inbound_addresses (
  user_id uuid primary key references public.profiles (id) on delete cascade,
  word_hash public.sha256_hex not null unique,
  created_at timestamptz not null default now(),
  -- When an order email last came in, so the app can say that it works.
  last_order_at timestamptz,
  -- The link Gmail sends to an address before it forwards to it, until the user opened it or a day
  -- has passed (`fsa-jobs purge-confirm-links`). Only a link that leads to Google's mail.
  confirm_url text check (
    confirm_url ~ '^https://mail(-settings)?\.google\.com/mail/' and char_length(confirm_url) <= 2000
  ),
  confirm_until timestamptz,
  constraint inbound_addresses_confirm_link_has_an_end
    check ((confirm_url is null) = (confirm_until is null))
);

comment on table public.inbound_addresses is
  'The secret word (as a SHA-256) of each account''s address for order emails; goes with the '
  'profile. No client access: the app asks the API.';

-- No client grant at all (the default privileges already give clients nothing). fsa_api writes for
-- many users, so it gets a policy instead of BYPASSRLS.
alter table public.inbound_addresses enable row level security;

grant select, insert, update, delete on public.inbound_addresses to fsa_api;

create policy inbound_addresses_fsa_api_all on public.inbound_addresses
  for all to fsa_api using (true) with check (true);
