-- parse_feedback.resolved_at (M2c-2 spec 6.10): when the owner resolved the report with
-- `fsa-jobs resolve-feedback`. A resolved report no longer pins its invoice's PDF
-- (`public.active_pin_started_at` counts open reports only). Pinned by
-- supabase/tests/014_feedback_resolved_at_test.sql.

alter table public.parse_feedback add column resolved_at timestamptz;

-- Backfill before the check: a report already resolved has no recorded time, so it takes this
-- migration's time, the latest it can have been resolved.
update public.parse_feedback set resolved_at = now() where status = 'resolved';

-- The status and the time move together: resolved iff it has a resolution time.
alter table public.parse_feedback
  add constraint parse_feedback_resolved_at_check
  check ((status = 'resolved') = (resolved_at is not null));

comment on column public.parse_feedback.resolved_at is
  'When the owner resolved the report (fsa-jobs resolve-feedback); null while it is open.';
