-- Grants and row-level security for every table in `public` (foundation spec 7.4 "Grants and
-- RLS", M2 design 7.3). Pinned by supabase/tests/001_grants_test.sql and 002_rls_test.sql.
--
-- * Clients (`authenticated`) may only SELECT: their own rows in the user tables, and the
--   shared merchants table. No client INSERT, UPDATE or DELETE anywhere.
-- * No client access at all to consent_audit, user_keys, security_events, rate_limits and
--   invoice_snapshots.
-- * anon and service_role get nothing; the API works through fsa_api.
-- * fsa_api writes for many users, so each table has a `TO fsa_api USING (true)` policy
--   (instead of BYPASSRLS, which member login roles would not inherit). The API still puts
--   an explicit user_id predicate on every query.

-- Belt and braces on top of the default privileges: nobody but the owner holds a grant yet.
revoke all on all tables in schema public from anon, authenticated, service_role, public;
revoke all on all sequences in schema public from anon, authenticated, service_role, public;
revoke all on all functions in schema public from anon, authenticated, service_role, public;

grant select, insert, update, delete on all tables in schema public to fsa_api;

grant select on
  public.profiles,
  public.consent_events,
  public.merchant_name_reports,
  public.invoices,
  public.orders,
  public.order_items,
  public.order_charges,
  public.parse_feedback,
  public.order_corrections,
  public.events,
  public.merchants
to authenticated;

do $$
declare
  table_name text;
begin
  -- Every table: RLS on, and full access for the API role.
  for table_name in
    select c.relname
    from pg_class c
    where c.relnamespace = 'public'::regnamespace and c.relkind = 'r'
  loop
    execute format('alter table public.%I enable row level security', table_name);
    execute format(
      'create policy %I on public.%I for all to fsa_api using (true) with check (true)',
      table_name || '_fsa_api_all',
      table_name
    );
  end loop;

  -- User tables: a signed-in user reads only their own rows. `(select auth.uid())` is
  -- evaluated once per query, not per row; every user_id column is indexed.
  foreach table_name in array array[
    'consent_events',
    'merchant_name_reports',
    'invoices',
    'orders',
    'order_items',
    'order_charges',
    'parse_feedback',
    'order_corrections',
    'events'
  ]
  loop
    execute format(
      'create policy %I on public.%I for select to authenticated'
      ' using (user_id = (select auth.uid()))',
      table_name || '_select_own',
      table_name
    );
  end loop;
end
$$;

-- profiles is keyed by the user id itself.
create policy profiles_select_own on public.profiles
  for select to authenticated using (id = (select auth.uid()));

-- Shared reference data: business identifiers only, readable by every signed-in user.
create policy merchants_select_all on public.merchants
  for select to authenticated using (true);
