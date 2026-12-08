-- Local development only (`npm run db:reset` runs this after the migrations). Never applied
-- to a hosted project.
--
-- fsa_api_local: the login role the API uses on the local stack, a member of the fsa_api group
-- role (inherits its grants and RLS policies). The password is a fixed local test value, also
-- recorded in api/.env.example; each hosted environment creates its own member role with a
-- secret password outside the migrations. Roles are cluster-wide and survive a reset, hence
-- the existence check.
do $$
begin
  if not exists (select 1 from pg_roles where rolname = 'fsa_api_local') then
    create role fsa_api_local login password 'fsa-api-local-only' in role fsa_api;
  else
    alter role fsa_api_local login password 'fsa-api-local-only';
    grant fsa_api to fsa_api_local;
  end if;
end
$$;
