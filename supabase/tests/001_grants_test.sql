-- Grants, default privileges and RLS switches for every table in `public`.
--
-- Table groups (global constraints, foundation spec 7.4 "Grants and RLS"):
--   user tables      : the signed-in user may SELECT their own rows (RLS), nothing else
--   merchants        : shared reference table, SELECT for `authenticated`
--   no-client tables : no client privilege at all
-- `fsa_api` (the API's group role) gets SELECT, INSERT, UPDATE, DELETE on every app table,
-- except `security_events`, which is append-only for it: SELECT and INSERT (M2c-2 spec 5.2),
-- and `account_subject_hashes`, which it only reads and adds to (M2c-2 spec 5.5).
-- `anon`, `service_role` and PUBLIC get nothing.
begin;

-- `supabase test db` installs pgTAP; this line only makes the file runnable on its own.
set local client_min_messages = warning;
create extension if not exists pgtap with schema extensions;

select plan(92);

-- The table list is pinned first, so the per-table checks below cover every table.
create temporary table expected_tables (
  name text primary key,
  client_read boolean not null,
  fsa_api_privileges text[] not null default array['SELECT', 'INSERT', 'UPDATE', 'DELETE']
)
on commit drop;
insert into expected_tables (name, client_read) values
  ('profiles', true),
  ('consent_events', true),
  ('merchant_name_reports', true),
  ('invoices', true),
  ('orders', true),
  ('order_items', true),
  ('order_charges', true),
  ('parse_feedback', true),
  ('order_corrections', true),
  ('events', true),
  ('merchants', true),
  ('consent_audit', false),
  ('user_keys', false),
  ('security_events', false),
  ('rate_limits', false),
  ('invoice_snapshots', false),
  ('account_subject_hashes', false),
  ('inbound_addresses', false);
update expected_tables
set fsa_api_privileges = array['SELECT', 'INSERT']
where name in ('security_events', 'account_subject_hashes');

select tables_are(
  'public',
  array(select name from expected_tables order by name),
  'public holds exactly the M2 tables'
);

-- 18 tests each: anon, service_role, authenticated, fsa_api.
select table_privs_are('public', name, 'anon', array[]::text[], format('anon: nothing on %s', name))
from expected_tables order by name;

select table_privs_are(
  'public', name, 'service_role', array[]::text[], format('service_role: nothing on %s', name)
)
from expected_tables order by name;

select table_privs_are(
  'public',
  name,
  'authenticated',
  case when client_read then array['SELECT'] else array[]::text[] end,
  format('authenticated: %s on %s', case when client_read then 'SELECT only' else 'nothing' end, name)
)
from expected_tables order by name;

select table_privs_are(
  'public',
  name,
  'fsa_api',
  fsa_api_privileges,
  format('fsa_api: %s on %s', array_to_string(fsa_api_privileges, ', '), name)
)
from expected_tables order by name;

-- table_privs_are does not know every privilege (e.g. MAINTAIN), so the raw ACLs are compared
-- too: apart from the owner, only these grants may exist.
select set_eq(
  $$
    select c.relname::text, coalesce(r.rolname, 'PUBLIC')::text, a.privilege_type::text
    from pg_class c
    cross join lateral aclexplode(c.relacl) a
    left join pg_roles r on r.oid = a.grantee
    where c.relnamespace = 'public'::regnamespace
      and c.relkind in ('r', 'p', 'v', 'm', 'f', 'S')
      and a.grantee <> c.relowner
  $$,
  $$
    select name, 'authenticated' as grantee, 'SELECT' as privilege
    from expected_tables where client_read
    union all
    select name, 'fsa_api', unnest(fsa_api_privileges)
    from expected_tables
  $$,
  'no other grant exists on any relation in public (PUBLIC, anon, service_role included)'
);

select is(
  (
    select count(*)
    from pg_class c
    where c.relnamespace = 'public'::regnamespace
      and c.relkind in ('r', 'p')
      and has_table_privilege(
        'public', c.oid, 'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
      )
  ),
  0::bigint,
  'PUBLIC has no privilege on any public table'
);

select ok(
  not has_schema_privilege('anon', 'public', 'USAGE'),
  'anon cannot use the public schema (not even through PUBLIC)'
);

select is(
  (
    select array_agg(t.typname::text order by t.typname)
    from pg_type t
    where t.typnamespace = 'public'::regnamespace
      and t.typtype in ('e', 'd')
      and has_type_privilege('anon', t.oid, 'USAGE')
  ),
  null::text[],
  'anon has no USAGE on any public enum or domain'
);

-- fsa_api may switch to `authenticated` for reads made for a user (M2 design 7.3), but never
-- inherits its privileges.
select ok(
  pg_has_role('fsa_api', 'authenticated', 'MEMBER'),
  'fsa_api is a member of authenticated (SET ROLE allowed)'
);
select ok(
  not pg_has_role('fsa_api', 'authenticated', 'USAGE'),
  'fsa_api does not inherit the privileges of authenticated'
);

select ok(
  not has_schema_privilege('fsa_api', 'public', 'CREATE'),
  'fsa_api cannot create objects in public (no DDL)'
);

select is(
  (
    select array[rolcanlogin, rolsuper, rolbypassrls, rolcreaterole, rolcreatedb, rolreplication]
    from pg_roles
    where rolname = 'fsa_api'
  ),
  array[false, false, false, false, false, false],
  'fsa_api is a plain NOLOGIN group role without BYPASSRLS or any admin attribute'
);

select is(
  (
    select count(*)
    from pg_class c
    where c.relnamespace = 'public'::regnamespace
      and c.relkind in ('r', 'p')
      and not c.relrowsecurity
  ),
  0::bigint,
  'RLS is enabled on every public table'
);

select is(
  (
    select count(*)
    from expected_tables t
    where not exists (
      select 1
      from pg_policies p
      where p.schemaname = 'public'
        and p.tablename = t.name
        and p.roles = array['fsa_api']::name[]
        and p.cmd = 'ALL'
    )
  ),
  0::bigint,
  'every public table has an fsa_api policy for all commands'
);

select is(
  (
    select count(*)
    from pg_policies
    where schemaname = 'public'
      and (roles && array['anon', 'authenticated', 'public']::name[])
      and cmd <> 'SELECT'
  ),
  0::bigint,
  'no client policy allows anything but SELECT'
);

select is(
  (select count(*) from pg_publication_tables where schemaname = 'public'),
  0::bigint,
  'no public table is in a replication (realtime) publication'
);

-- Data minimisation (CLAUDE.md "Data we store"): no column may hold a contact detail.
select is(
  (
    select array_agg(format('%s.%s', table_name, column_name)::text)
    from information_schema.columns
    where table_schema = 'public'
      and column_name ~* '(address|phone|mobile|email)'
  ),
  null::text[],
  'no public column is named like an address, phone number or email'
);

-- Default privileges: an object created after the migrations, by the role that runs them,
-- must not be reachable by any client role.
create table public.zz_default_acl_probe (id int);
create sequence public.zz_default_acl_probe_seq;
create function public.zz_default_acl_probe_fn() returns int language sql as 'select 1';

select table_privs_are(
  'public', 'zz_default_acl_probe', 'anon', array[]::text[], 'new table: no grant for anon'
);
select table_privs_are(
  'public',
  'zz_default_acl_probe',
  'authenticated',
  array[]::text[],
  'new table: no grant for authenticated'
);
select table_privs_are(
  'public',
  'zz_default_acl_probe',
  'service_role',
  array[]::text[],
  'new table: no grant for service_role'
);
select is(
  (
    select count(*)
    from aclexplode((select relacl from pg_class where oid = 'public.zz_default_acl_probe'::regclass))
    where grantee <> 'postgres'::regrole
  ),
  0::bigint,
  'new table: no grant for anyone but its owner (PUBLIC included)'
);
select ok(
  not has_sequence_privilege('anon', 'public.zz_default_acl_probe_seq', 'USAGE, SELECT, UPDATE')
  and not has_sequence_privilege(
    'authenticated', 'public.zz_default_acl_probe_seq', 'USAGE, SELECT, UPDATE'
  )
  and not has_sequence_privilege(
    'service_role', 'public.zz_default_acl_probe_seq', 'USAGE, SELECT, UPDATE'
  ),
  'new sequence: no grant for anon, authenticated or service_role'
);
select ok(
  not has_function_privilege('public', 'public.zz_default_acl_probe_fn()', 'EXECUTE')
  and not has_function_privilege('anon', 'public.zz_default_acl_probe_fn()', 'EXECUTE')
  and not has_function_privilege('authenticated', 'public.zz_default_acl_probe_fn()', 'EXECUTE')
  and not has_function_privilege('service_role', 'public.zz_default_acl_probe_fn()', 'EXECUTE'),
  'new function: no EXECUTE for PUBLIC, anon, authenticated or service_role'
);

select * from finish();
rollback;
