-- The limit on new accounts (20261228120000_account_limit.sql, accounts design section 3).
begin;

-- `supabase test db` installs pgTAP; this line only makes the file runnable on its own.
set local client_min_messages = warning;
create extension if not exists pgtap with schema extensions;

select plan(6);

select is(public.account_limit(), 100, 'the free plans carry 100 accounts');
select ok(
  has_function_privilege('supabase_auth_admin', 'public.limit_new_accounts(jsonb)', 'EXECUTE')
  and has_function_privilege('supabase_auth_admin', 'public.account_limit()', 'EXECUTE')
  and has_schema_privilege('supabase_auth_admin', 'public', 'USAGE')
  and has_table_privilege('supabase_auth_admin', 'auth.users', 'SELECT'),
  'the sign-in service may ask'
);

-- Below, a limit of two more than there are proven accounts now, whatever the local data.
do $$
begin
  execute format(
    'create or replace function public.account_limit() returns integer language sql immutable '
    'set search_path = '''' as ''select %s''',
    (select count(*) from auth.users where email_confirmed_at is not null) + 2
  );
end
$$;
insert into auth.users (id, email, email_confirmed_at)
values
  (gen_random_uuid(), 'limit-1@example.com', now()),
  (gen_random_uuid(), 'limit-2@example.com', null),
  (gen_random_uuid(), 'limit-3@example.com', null);

select is(
  public.limit_new_accounts('{}'), '{}'::jsonb,
  'one place is left: addresses nobody has proven take none'
);
update auth.users set email_confirmed_at = now() where email = 'limit-2@example.com';
select is(
  public.limit_new_accounts('{}') #>> '{error,message}', 'account_limit_reached',
  'at the limit a new account is refused, by the message the app knows'
);
select is(
  public.limit_new_accounts('{}') #>> '{error,http_code}', '403', 'the refusal is a 403'
);
delete from auth.users where email = 'limit-1@example.com';
select is(
  public.limit_new_accounts('{}'), '{}'::jsonb, 'a deleted account gives its place back'
);

select * from finish();
rollback;
