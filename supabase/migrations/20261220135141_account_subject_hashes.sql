-- The account's subject-hash history (M2c-2 spec 5.5, threat model 2.11). Pinned by
-- supabase/tests/013_account_subject_hashes_test.sql, 001_grants_test.sql and 002_rls_test.sql.
--
-- Supabase Auth lets a signed-in client change its email, and consent_audit names a person only
-- by the HMAC of their email (subject_hash). This table records each hash an account has
-- consented under, with the window in which the account held that address:
-- * first_seen_at: when the account recorded the hash (the consent's transaction time);
-- * last_seen_at: when the window closed, null while it is open. A window closes when the
--   account records another hash, or when another account records the same hash (the address
--   moved to them).
-- The export and the deletion match a consent_audit row only inside one of the account's
-- windows, so a later holder's rows under the same address are never this account's. An
-- address the account holds again opens a new window (a new row): the gap between the two
-- belongs to whoever held it then. The consent gate asks for consent again when the token's
-- address is not in the history.
--
-- No backfill: a migration cannot compute the HMAC (the key lives in the app's settings). A
-- profile with an empty history is accepted once by the gate, which then records its hash.

create table public.account_subject_hashes (
  user_id uuid not null references public.profiles (id) on delete cascade,
  subject_hash public.sha256_hex not null,
  hmac_key_id text not null check (hmac_key_id <> ''),
  first_seen_at timestamptz not null,
  last_seen_at timestamptz check (last_seen_at >= first_seen_at),
  primary key (user_id, subject_hash, first_seen_at)
);

-- At most one open window per account and hash.
create unique index account_subject_hashes_one_open_idx
  on public.account_subject_hashes (user_id, subject_hash)
  where last_seen_at is null;

-- Closing another account's open window looks the hash up across accounts.
create index account_subject_hashes_open_hash_idx
  on public.account_subject_hashes (subject_hash)
  where last_seen_at is null;

comment on table public.account_subject_hashes is
  'Each subject hash (HMAC of the normalised email) the account consented under, with the '
  'window the account held that address; goes with the profile. No client access.';

-- As consent_audit: no client grant at all (the default privileges already give clients
-- nothing). The API reads, adds rows and closes or opens windows (UPDATE of last_seen_at only);
-- rows are removed by the cascade from the profile. fsa_api writes for many users, so it gets
-- a policy instead of BYPASSRLS (rls_policies).
alter table public.account_subject_hashes enable row level security;

grant select, insert on public.account_subject_hashes to fsa_api;
grant update (last_seen_at) on public.account_subject_hashes to fsa_api;

create policy account_subject_hashes_fsa_api_all on public.account_subject_hashes
  for all to fsa_api using (true) with check (true);
