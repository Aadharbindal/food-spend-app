-- The backup role (M4 design 6.4). Pinned by supabase/tests/015_backup_role_test.sql.

-- fsa_backup: the group role `fsa-backup` dumps the database as (`pg_dump --role=fsa_backup`).
-- It reads every table and changes none: pg_read_all_data is SELECT everywhere, and BYPASSRLS lets
-- pg_dump read all rows (it refuses to dump a table whose policies would hide some). NOLOGIN:
-- each environment creates its own login as a member (local: `fsa_backup_local` in
-- supabase/seed.sql). Neither fsa_api nor fsa_jobs is a member, so a compromised API host cannot
-- read past the policies. Roles are cluster-wide and survive a `db reset`, hence the check.
do $$
begin
  if not exists (select 1 from pg_roles where rolname = 'fsa_backup') then
    create role fsa_backup nologin nosuperuser nocreatedb nocreaterole noreplication bypassrls;
  end if;
  grant pg_read_all_data to fsa_backup;
end
$$;
