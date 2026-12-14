-- Feedback pins and the one definition of "the PDF is held" (M2c-1 spec 7.5 and 7.11, backlog
-- T8R pin time). Pinned by supabase/tests/007_feedback_pins_test.sql and 003_functions_test.sql.
--
-- * parse_feedback.pinned_at: when that feedback pinned the invoice's PDF (null: no pin). An
--   invoice is pinned while one of its feedback rows is `open` with pinned_at inside the 60-day
--   cap; resolving it, or the cap passing, releases it. A new pin on an invoice that already
--   has an open pin takes the earliest open pin's time (POST /v1/feedback), so the cap cannot
--   be extended.
-- * invoices.pinned_for_feedback was never written; the fact now lives on the feedback rows
--   only, so it is stored once. No hosted data exists yet.
-- * Three SQL functions are the single definition of the 60-day cap and of "held", used by the
--   feedback pin check, GET /v1/invoices/{id}/pdf, the export's PDF list and the M2c-2
--   purge-pdfs job.
--
-- Like every function in public they are SECURITY INVOKER with an empty search_path: they read
-- with their caller's privileges and RLS, so they reveal nothing their caller could not already
-- read. Only fsa_api may execute them (pre-flight F2): the API calls them with an explicit
-- user id, and no client role is granted any function in public (003_functions_test.sql).

alter table public.parse_feedback add column pinned_at timestamptz;

comment on column public.parse_feedback.pinned_at is
  'When this feedback pinned the invoice''s PDF (the earliest open pin''s time if one was '
  'active); null when it pins nothing. A pin holds the PDF at most feedback_pin_cap() from it.';

alter table public.invoices drop column pinned_for_feedback;

-- The longest a feedback pin holds a PDF.
create function public.feedback_pin_cap()
returns interval
language sql
immutable
security invoker
set search_path = ''
as $$ select interval '60 days' $$;

-- Earliest pinned_at among the invoice's open feedback still inside the cap at p_now; null if
-- none.
create function public.active_pin_started_at(
  p_invoice_id uuid,
  p_user_id uuid,
  p_now timestamptz
)
returns timestamptz
language sql
stable
security invoker
set search_path = ''
as $$
  select min(f.pinned_at)
  from public.parse_feedback f
  where f.invoice_id = p_invoice_id
    and f.user_id = p_user_id
    and f.status = 'open'
    and f.pinned_at > p_now - public.feedback_pin_cap()
$$;

-- Until when the invoice's PDF is held: the later of its retention end and its active pin's
-- end. Null when it is not held at p_now: no PDF path, the PDF deleted, or both ends passed.
create function public.pdf_held_until(
  p_invoice_id uuid,
  p_user_id uuid,
  p_now timestamptz
)
returns timestamptz
language sql
stable
security invoker
set search_path = ''
as $$
  select h.until
  from (
    select greatest(
      i.pdf_expires_at,
      public.active_pin_started_at(i.id, i.user_id, p_now) + public.feedback_pin_cap()
    ) as until
    from public.invoices i
    where i.id = p_invoice_id
      and i.user_id = p_user_id
      and i.storage_path is not null
      and i.pdf_deleted_at is null
  ) h
  where h.until > p_now
$$;

-- The default privileges already leave a new function executable by its owner only; the
-- revoke restates it next to the one grant.
revoke all on function
  public.feedback_pin_cap(),
  public.active_pin_started_at(uuid, uuid, timestamptz),
  public.pdf_held_until(uuid, uuid, timestamptz)
from public, anon, authenticated, service_role;

grant execute on function
  public.feedback_pin_cap(),
  public.active_pin_started_at(uuid, uuid, timestamptz),
  public.pdf_held_until(uuid, uuid, timestamptz)
to fsa_api;
