-- ##########################################################################################
-- ##  WARNING: LOCAL DEVELOPMENT ONLY. NEVER RUN THIS AGAINST A HOSTED PROJECT.            ##
-- ##  Never use `supabase db push --include-seed` (or paste this file into a hosted SQL    ##
-- ##  editor): it creates a LOGIN role whose password is published in this repository and ##
-- ##  that can read and write every user's data.                                          ##
-- ##########################################################################################
--
-- `npm run db:reset` runs this after the migrations.
--
-- fsa_api_local: the login role the API uses on the local stack, a member of the fsa_api group
-- role (inherits its grants and RLS policies). The password is a fixed local test value, also
-- recorded in api/.env.example; each hosted environment creates its own member role with a
-- secret password outside the migrations. Roles are cluster-wide and survive a reset, hence
-- the existence check.
do $$
begin
  -- Guard: refuse to run anywhere but the Supabase CLI's local stack. That stack runs without
  -- TLS and sets app.settings.jwt_secret to the CLI's published default secret (compared by
  -- its MD5 so the value is not repeated here). A hosted project has TLS on and its own secret.
  if current_setting('ssl') <> 'off'
    or md5(coalesce(current_setting('app.settings.jwt_secret', true), ''))
      <> '2a60121f68a3f2b1fb7de7040cb89646'
  then
    raise exception 'supabase/seed.sql is for the local Supabase stack only; refusing to run';
  end if;

  if not exists (select 1 from pg_roles where rolname = 'fsa_api_local') then
    create role fsa_api_local login password 'fsa-api-local-only' in role fsa_api;
  else
    alter role fsa_api_local login password 'fsa-api-local-only';
    grant fsa_api to fsa_api_local;
  end if;
end
$$;
