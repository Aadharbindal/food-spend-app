-- Open sign-up with a limit (accounts design, section 3). Pinned by
-- supabase/tests/016_account_limit_test.sql.

-- How many accounts there may be: what the free plans carry. To change it, replace this function in
-- a new migration.
create function public.account_limit()
returns integer
language sql
immutable
set search_path = ''
as $$ select 100 $$;

-- Supabase Auth's "before user created" hook: refuses a new account once there are enough. Only
-- accounts whose email is proven count, so nobody can fill the places with addresses that are not
-- theirs. The count is taken when an account is made, not when its email is proven: accounts made
-- before the limit was reached may still be proven after it, so it can be overshot. Accepted: the
-- limit protects free plans, not data (docs/security/threat-model.md).
-- The app knows the refusal by its message (app/src/features/auth/signIn.ts).
create function public.limit_new_accounts(event jsonb)
returns jsonb
language plpgsql
stable
set search_path = ''
as $$
begin
  if (select count(*) from auth.users where email_confirmed_at is not null)
    >= public.account_limit()
  then
    return jsonb_build_object(
      'error', jsonb_build_object('http_code', 403, 'message', 'account_limit_reached')
    );
  end if;
  return '{}'::jsonb;
end
$$;

revoke execute on function public.account_limit() from public, anon, authenticated, service_role;
revoke execute on function public.limit_new_accounts(jsonb)
from public, anon, authenticated, service_role;
grant usage on schema public to supabase_auth_admin;
grant execute on function public.account_limit() to supabase_auth_admin;
grant execute on function public.limit_new_accounts(jsonb) to supabase_auth_admin;
