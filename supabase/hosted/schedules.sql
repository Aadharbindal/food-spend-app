-- The timers that start the maintenance jobs and the backup (M4 design 5.2). The free host has no
-- scheduler, so this project's pg_cron calls the job server (api/src/app/jobs/server.py).
--
-- Not a migration: a local stack must call nobody. Run it as a whole in the main hosted project's
-- SQL editor, once the job server is up; running it again is safe. First put the address and the
-- signing key in Vault (Integrations, Vault), so that neither is ever in a query that is saved:
--
--   jobs_url           https://<the job server's address>, with no slash at the end
--   jobs_signing_key   the same value as the job server's JOBS_SIGNING_KEY
--
-- pg_net keeps a request in net.http_request_queue until it is sent, and every database login can
-- read that table. So a call holds no secret, only a signature for its own path that the job server
-- takes for five minutes.
-- api/tests/db/test_schedules.py tests this file.

begin;

create extension if not exists pg_cron;
create extension if not exists pg_net;
create extension if not exists pgcrypto with schema extensions;
create schema if not exists private;

create or replace function private.call_jobs(job_group text)
returns void
language plpgsql
set search_path = ''
as $$
declare
  jobs_url text := (select decrypted_secret from vault.decrypted_secrets where name = 'jobs_url');
  signing_key text := (
    select decrypted_secret from vault.decrypted_secrets where name = 'jobs_signing_key'
  );
  path text := '/run/' || job_group;
  sent_at text := extract(epoch from clock_timestamp())::bigint::text;
begin
  if jobs_url is null or signing_key is null then
    raise exception 'jobs_url or jobs_signing_key is not in Vault';
  end if;
  perform net.http_post(
    url := jobs_url || path,
    headers := jsonb_build_object(
      'Authorization',
      'Signature ' || sent_at || '.'
        || encode(extensions.hmac(sent_at || '.' || path, signing_key, 'sha256'), 'hex')
    ),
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
