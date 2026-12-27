-- The timers that start the maintenance jobs and the backup (M4 design 5.2). The free host has no
-- scheduler, so this project's pg_cron calls the job server (api/src/app/jobs/server.py).
--
-- Not a migration: a local stack must call nobody. Run it as a whole in the main hosted project's
-- SQL editor, once the job server is up; running it again is safe. First put the address and the
-- token in Vault (Integrations, Vault), so that neither is ever in a query that is saved:
--
--   jobs_url     https://<the job server's address>, with no slash at the end
--   jobs_token   the same value as the job server's JOBS_TOKEN
--
-- pg_net keeps a request, its token included, in net.http_request_queue until it is sent, and every
-- database login can read that table. The token only starts jobs that are safe to repeat.
-- api/tests/db/test_schedules.py tests this file.

begin;

create extension if not exists pg_cron;
create extension if not exists pg_net;
create schema if not exists private;

create or replace function private.call_jobs(job_group text)
returns void
language plpgsql
set search_path = ''
as $$
declare
  jobs_url text := (select decrypted_secret from vault.decrypted_secrets where name = 'jobs_url');
  jobs_token text := (
    select decrypted_secret from vault.decrypted_secrets where name = 'jobs_token'
  );
begin
  if jobs_url is null or jobs_token is null then
    raise exception 'jobs_url or jobs_token is not in Vault';
  end if;
  perform net.http_post(
    url := jobs_url || '/run/' || job_group,
    headers := jsonb_build_object('Authorization', 'Bearer ' || jobs_token),
    timeout_milliseconds := 90000 -- a sleeping server takes about a minute to wake
  );
end;
$$;

revoke all on schema private from public;
revoke all on function private.call_jobs(text) from public;

-- Times are UTC. Each group is called twice: the first call may only wake the server, which runs a
-- group once in 30 minutes however often it is asked.
select cron.schedule('jobs hourly', '7 */3 * * *', $$select private.call_jobs('hourly')$$);
select cron.schedule('jobs hourly again', '12 */3 * * *', $$select private.call_jobs('hourly')$$);
select cron.schedule('jobs daily', '37 20 * * *', $$select private.call_jobs('daily')$$);
select cron.schedule('jobs daily again', '42 20 * * *', $$select private.call_jobs('daily')$$);
select cron.schedule('jobs backup', '12 21 * * *', $$select private.call_jobs('backup')$$);
select cron.schedule('jobs backup again', '17 21 * * *', $$select private.call_jobs('backup')$$);
select cron.schedule('jobs weekly', '37 21 * * 0', $$select private.call_jobs('weekly')$$);
select cron.schedule('jobs weekly again', '42 21 * * 0', $$select private.call_jobs('weekly')$$);
-- pg_cron keeps a row for every run and never removes one.
select cron.schedule(
  'forget old runs',
  '27 22 * * 0',
  $$delete from cron.job_run_details where end_time < now() - interval '14 days'$$
);

commit;
