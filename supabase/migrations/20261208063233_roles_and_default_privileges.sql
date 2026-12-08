-- Roles and default privileges. Runs before any app object exists, so nothing created later
-- in `public` by the migration role is ever reachable by a client role without an explicit
-- GRANT in a migration (fail closed; M2 design 7.3, foundation spec 7.4 "Grants and RLS").

-- fsa_api: the API's group role. NOLOGIN: each environment creates its own login role as a
-- member (local: `fsa_api_local` in supabase/seed.sql), so no password lives in a migration.
-- No BYPASSRLS: it is not inherited by member roles, so every table gets an explicit
-- `TO fsa_api` policy instead (rls_policies migration). Roles are cluster-wide and survive a
-- `db reset`, hence the existence check.
do $$
begin
  if not exists (select 1 from pg_roles where rolname = 'fsa_api') then
    create role fsa_api nologin nosuperuser nocreatedb nocreaterole noreplication nobypassrls;
  end if;
end
$$;

-- Reads made *for* a user run as `authenticated` with the user's claims, so RLS rejects
-- another user's row even if a query forgets its user_id predicate (M2 design 7.3). fsa_api
-- may therefore SET ROLE authenticated, but never inherits its privileges (INHERIT FALSE):
-- e.g. Storage grants authenticated much more than fsa_api needs.
grant authenticated to fsa_api with inherit false, set true;

-- Default privileges of the role that runs migrations (postgres). Supabase grants everything
-- to anon, authenticated and service_role by default (cloud: `auto_expose_new_tables`), so
-- those grants are revoked for every future table, sequence and function in `public`.
alter default privileges for role postgres in schema public
  revoke all on tables from anon, authenticated, service_role, public;
alter default privileges for role postgres in schema public
  revoke all on sequences from anon, authenticated, service_role, public;
alter default privileges for role postgres in schema public
  revoke all on functions from anon, authenticated, service_role, public;
-- EXECUTE on functions and USAGE on types for PUBLIC are global (not per-schema) defaults, so
-- they are revoked globally. Reading or writing a column of an enum or domain type needs no
-- type privilege; creating objects with it does, and only postgres does that.
alter default privileges for role postgres
  revoke execute on functions from public;
alter default privileges for role postgres
  revoke usage on types from public;

-- Schema access is granted by name: anon gets nothing at all in public, not even USAGE. The
-- PUBLIC grant goes too, so a role only reaches public if it is listed here (the Supabase
-- platform roles work in their own schemas; checked with Auth, Storage and PostgREST on a
-- local reset). fsa_api gets USAGE but never CREATE.
revoke usage on schema public from public, anon;
grant usage on schema public to authenticated, service_role, fsa_api;
