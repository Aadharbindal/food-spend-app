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

-- Default privileges of the role that runs migrations (postgres). Supabase grants everything
-- to anon, authenticated and service_role by default (cloud: `auto_expose_new_tables`), so
-- those grants are revoked for every future table, sequence and function in `public`.
alter default privileges for role postgres in schema public
  revoke all on tables from anon, authenticated, service_role, public;
alter default privileges for role postgres in schema public
  revoke all on sequences from anon, authenticated, service_role, public;
alter default privileges for role postgres in schema public
  revoke all on functions from anon, authenticated, service_role, public;
-- EXECUTE for PUBLIC is a global (not per-schema) default, so it is revoked globally.
alter default privileges for role postgres
  revoke execute on functions from public;

-- anon has no privilege on anything in public: its direct schema grant goes too (it keeps
-- USAGE through PUBLIC, which platform roles rely on and which reaches no data). authenticated
-- keeps USAGE (its table grants are explicit); fsa_api gets USAGE but never CREATE.
revoke usage on schema public from anon;
grant usage on schema public to fsa_api;
