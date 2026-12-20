-- The account's subject-hash history (M2c-2 spec 5.5, threat model 2.11). Pinned by
-- supabase/tests/013_account_subject_hashes_test.sql, 001_grants_test.sql and 002_rls_test.sql.
--
-- Supabase Auth lets a signed-in client change its email, and consent_audit names a person only
-- by the HMAC of their email (subject_hash). This table records every hash an account has
-- consented under, so the export and the deletion find the consent_audit rows written under an
-- old address, and the consent gate asks for consent again when the token's address is new.
--
-- No backfill: a migration cannot compute the HMAC (the key lives in the app's settings). A
-- profile with an empty history is accepted once by the gate, which then records its hash.

create table public.account_subject_hashes (
  user_id uuid not null references public.profiles (id) on delete cascade,
  subject_hash public.sha256_hex not null,
  hmac_key_id text not null check (hmac_key_id <> ''),
  first_seen_at timestamptz not null,
  primary key (user_id, subject_hash)
);

comment on table public.account_subject_hashes is
  'Every subject hash (HMAC of the normalised email) the account consented under; goes with the '
  'profile. No client access.';

-- As consent_audit: no client grant at all (the default privileges already give clients
-- nothing). The API only reads and adds rows; they are removed by the cascade from the profile.
-- fsa_api writes for many users, so it gets a policy instead of BYPASSRLS (rls_policies).
alter table public.account_subject_hashes enable row level security;

grant select, insert on public.account_subject_hashes to fsa_api;

create policy account_subject_hashes_fsa_api_all on public.account_subject_hashes
  for all to fsa_api using (true) with check (true);
