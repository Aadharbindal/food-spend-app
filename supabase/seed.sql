-- ##########################################################################################
-- ##  WARNING: LOCAL DEVELOPMENT ONLY. NEVER RUN THIS AGAINST A HOSTED PROJECT.            ##
-- ##  Never use `supabase db push --include-seed` (or paste this file into a hosted SQL    ##
-- ##  editor): it creates LOGIN roles whose passwords are published in this repository    ##
-- ##  and that can read and write every user's data.                                      ##
-- ##########################################################################################
--
-- `npm run db:reset` runs this after the migrations.
--
-- fsa_api_local: the login role the API uses on the local stack, a member of the fsa_api group
-- role (inherits its grants and RLS policies). The password is a fixed local test value; each
-- hosted environment creates its own member role with a secret password outside the
-- migrations. Roles are cluster-wide and survive a reset, hence the existence check.
--
-- The same local test password is also in these tracked files; change all of them together:
-- * api/.env.example (DATABASE_URL)
-- * supabase/tests/002_rls_test.sql (the dblink login as fsa_api_local)
--
-- fsa_jobs_local: the login role the `fsa-jobs` CLI uses on the local stack, a member of the
-- fsa_jobs group role (which is itself in fsa_api). Same rules: a fixed local test password,
-- and each hosted environment creates its own member role with a secret password.
-- Its password is also in api/.env.jobs.example (DATABASE_URL); change both together.
--
-- fsa_backup_local: the login `fsa-backup` uses on the local stack, a member of fsa_backup. Same
-- rules; its password is also in api/.env.backup.example (DATABASE_URL).
do $$
begin
  -- Guard: refuse to run anywhere but the Supabase CLI's local stack. That stack runs without
  -- TLS and sets app.settings.jwt_secret to the CLI's published default secret (compared by
  -- its MD5 so the value is not repeated here). A hosted project has TLS on and its own secret.
  -- The hash depends on the CLI's default local JWT secret (CLI pinned in package.json). A CLI
  -- upgrade that changes that default, or stops setting app.settings.jwt_secret, makes
  -- `db:reset` fail here: then update the hash to the MD5 of the new default.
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

  if not exists (select 1 from pg_roles where rolname = 'fsa_jobs_local') then
    create role fsa_jobs_local login password 'fsa-jobs-local-only' in role fsa_jobs;
  else
    alter role fsa_jobs_local login password 'fsa-jobs-local-only';
    grant fsa_jobs to fsa_jobs_local;
  end if;

  if not exists (select 1 from pg_roles where rolname = 'fsa_backup_local') then
    create role fsa_backup_local login password 'fsa-backup-local-only' in role fsa_backup;
  else
    alter role fsa_backup_local login password 'fsa-backup-local-only';
    grant fsa_backup to fsa_backup_local;
  end if;
end
$$;
