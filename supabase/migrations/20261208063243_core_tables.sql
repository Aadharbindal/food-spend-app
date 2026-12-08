-- Core tables: foundation spec 7.4 with the M2 design 7.4 additions.
--
-- Conventions (global constraints):
-- * Money is integer paise (`bigint`), never numeric or float. Times are `timestamptz`.
-- * Every table has `created_at`.
-- * User-owned tables carry `user_id` -> auth.users ON DELETE CASCADE, so deleting the auth
--   user (DELETE /v1/me) removes every row they own. Child rows also reference their parent
--   through (parent_id, user_id), so a row can never hang under another user's parent.
-- * No address, phone number or email column anywhere (CLAUDE.md "Data we store").
-- * Grants and policies live in the rls_policies migration.

-- Lowercase hex SHA-256 / HMAC-SHA256 digest.
create domain public.sha256_hex as text check (value ~ '^[0-9a-f]{64}$');

-- ---------------------------------------------------------------------------------------
-- Shared reference table (not user-owned)

-- Business identifiers only. Ruling R21: keyed on (platform, GSTIN), or (platform, FSSAI)
-- when unregistered; name_raw stays null until >= 2 distinct users report the same name.
create table public.merchants (
  id uuid primary key default gen_random_uuid(),
  platform public.platform not null,
  name_raw text,
  gstin text,
  fssai text,
  city text,
  state text,
  created_at timestamptz not null default now(),
  constraint merchants_keyed check (gstin is not null or fssai is not null)
);
create unique index merchants_platform_gstin_key on public.merchants (platform, gstin)
  where gstin is not null;
create unique index merchants_platform_fssai_key on public.merchants (platform, fssai)
  where gstin is null;

-- ---------------------------------------------------------------------------------------
-- User-owned tables

-- One row per user. No name column: the Google name and photo are discarded.
create table public.profiles (
  id uuid primary key references auth.users (id) on delete cascade,
  consent_version text,
  consented_at timestamptz,
  tombstoned_at timestamptz,
  last_active_at timestamptz,
  created_at timestamptz not null default now(),
  constraint profiles_consent_pair check ((consent_version is null) = (consented_at is null))
);

create table public.consent_events (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  purpose public.consent_purpose not null,
  notice_version text not null,
  notice_sha256 public.sha256_hex not null,
  age_confirmed boolean not null,
  action public.consent_action not null,
  at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  -- Consent is only valid from someone who confirmed they are 18 or older (spec 7.7).
  constraint consent_events_grant_needs_age check (action = 'withdrawn' or age_confirmed)
);
create index consent_events_user_id_idx on public.consent_events (user_id);

-- Per-user data key wrapped by the master key; deleting it crypto-shreds the user's PDFs and
-- snapshots, including copies in backups.
create table public.user_keys (
  user_id uuid primary key references auth.users (id) on delete cascade,
  wrapped_dek bytea not null,
  master_key_id text not null,
  created_at timestamptz not null default now()
);

create table public.orders (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  platform public.platform not null,
  external_order_id text not null check (external_order_id <> ''),
  -- Null when the merchant has neither GSTIN nor FSSAI (M2 design 7.4). Merchants are never
  -- deleted while an order points at them.
  merchant_id uuid references public.merchants (id) on delete restrict,
  -- The restaurant name as printed on this user's invoice (ruling R21).
  merchant_name_raw text,
  ordered_at timestamptz not null,
  ordered_at_precision public.time_precision not null,
  currency text not null default 'INR' check (currency ~ '^[A-Z]{3}$'),
  completeness public.order_completeness not null,
  item_total bigint not null check (item_total >= 0),
  discount_total bigint not null check (discount_total <= 0),
  fee_total bigint not null,
  tax_total bigint not null,
  grand_total bigint not null check (grand_total >= 0),
  created_at timestamptz not null default now(),
  constraint orders_user_order_key unique (user_id, platform, external_order_id),
  -- Target of the (order_id, user_id) foreign keys below.
  constraint orders_id_user_key unique (id, user_id)
);
create index orders_user_id_ordered_at_idx on public.orders (user_id, ordered_at);
create index orders_merchant_id_idx on public.orders (merchant_id);

-- The original file name is never stored.
create table public.invoices (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  -- Null while the invoice creates no order (M2 design 7.3). Deleting an order deletes all
  -- its invoices (M2 design 7.9); their blobs are removed by the orphan sweep.
  order_id uuid,
  -- Null until parsed: a refused file is not known to be any platform's invoice.
  platform public.platform,
  doc_kind public.doc_kind,
  external_order_id text,
  -- `{user_id}/{invoice_id}` in the private bucket; null when no PDF is kept.
  storage_path text,
  sha256 public.sha256_hex not null,
  status public.invoice_status not null default 'processing',
  error_code public.error_code,
  parser_version text,
  layout_fingerprint text,
  confidence double precision check (confidence between 0 and 1),
  review_reasons public.review_reason[] not null default '{}',
  snapshot_status public.snapshot_status,
  uploaded_at timestamptz not null default now(),
  pdf_expires_at timestamptz,
  pdf_deleted_at timestamptz,
  pinned_for_feedback boolean not null default false,
  created_at timestamptz not null default now(),
  -- Re-uploading the same bytes returns the existing row. There is deliberately no unique
  -- (user_id, platform, external_order_id, doc_kind): re-downloads are normal (M2 design 7.4).
  constraint invoices_user_sha256_key unique (user_id, sha256),
  constraint invoices_id_user_key unique (id, user_id),
  -- Target of the order_items/order_charges source foreign keys: a source invoice must belong
  -- to the same order (and user) as its children.
  constraint invoices_id_order_user_key unique (id, order_id, user_id),
  constraint invoices_order_fk foreign key (order_id, user_id)
    references public.orders (id, user_id) on delete cascade,
  constraint invoices_error_code_iff_failed check ((status = 'failed') = (error_code is not null)),
  -- Mirrors ParseOutcome: needs_review exactly when there is a review reason.
  constraint invoices_review_reasons_iff_needs_review
    check ((status = 'needs_review') = (cardinality(review_reasons) > 0)),
  -- Mirrors ParseOutcome: every parsed outcome says whether its snapshot was kept.
  constraint invoices_snapshot_status_iff_parsed
    check ((snapshot_status is not null) = (status in ('parsed', 'needs_review'))),
  -- No PDF is stored for a failed invoice (M2 design 7.9), and a PDF path can only point
  -- into the owner's own prefix.
  constraint invoices_storage_path_own_prefix check (
    storage_path is null
    or (status <> 'failed' and storage_path = user_id::text || '/' || id::text)
  )
);
create index invoices_order_id_user_id_idx on public.invoices (order_id, user_id);
create index invoices_user_order_lookup_idx
  on public.invoices (user_id, platform, external_order_id);

-- Encrypted redacted document (format v1, M2 design 7.2). Exists only for an invoice whose
-- snapshot_status is `stored` (enforced by a trigger in a later migration).
create table public.invoice_snapshots (
  invoice_id uuid primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  ciphertext bytea not null,
  schema_version integer not null check (schema_version >= 1),
  created_at timestamptz not null default now(),
  constraint invoice_snapshots_invoice_fk foreign key (invoice_id, user_id)
    references public.invoices (id, user_id) on delete cascade
);
-- The primary key already indexes the (invoice_id, user_id) foreign key's leading column.
create index invoice_snapshots_user_id_idx on public.invoice_snapshots (user_id);

-- The printed name each user reported for a merchant, for ruling R21's 2-user rule.
create table public.merchant_name_reports (
  id uuid primary key default gen_random_uuid(),
  merchant_id uuid not null references public.merchants (id) on delete restrict,
  user_id uuid not null references auth.users (id) on delete cascade,
  name_normalised text not null check (name_normalised <> ''),
  at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  constraint merchant_name_reports_merchant_user_key unique (merchant_id, user_id)
);
create index merchant_name_reports_user_id_idx on public.merchant_name_reports (user_id);

-- Children of an order come from exactly one source invoice. An invoice that is still a
-- source cannot be deleted until its children are replaced (no action), see M2 design 7.9.
-- The source foreign keys include order_id, so the source is always an invoice of that order.
create table public.order_items (
  id uuid primary key default gen_random_uuid(),
  order_id uuid not null,
  user_id uuid not null references auth.users (id) on delete cascade,
  source_invoice_id uuid not null,
  line_no integer not null check (line_no >= 1),
  line_kind public.line_kind not null,
  parent_item_id uuid,
  -- Exactly as printed; splitting off a base name is normalisation's job.
  raw_name text not null check (raw_name <> ''),
  variant_raw text,
  is_veg boolean,
  quantity numeric not null check (quantity > 0),
  quantity_unit text,
  unit_price bigint not null check (unit_price >= 0),
  line_total bigint not null check (line_total >= 0),
  -- Filled by normalisation (sub-project 3), which adds the foreign key with its table.
  normalised_item_id uuid,
  created_at timestamptz not null default now(),
  -- Stable key so normalisation links survive re-parsing.
  constraint order_items_source_line_key unique (source_invoice_id, line_no),
  constraint order_items_id_order_key unique (id, order_id),
  constraint order_items_order_fk foreign key (order_id, user_id)
    references public.orders (id, user_id) on delete cascade,
  constraint order_items_source_invoice_fk foreign key (source_invoice_id, order_id, user_id)
    references public.invoices (id, order_id, user_id) on delete no action,
  -- An add-on or combo component goes with its parent line, inside the same order.
  constraint order_items_parent_fk foreign key (parent_item_id, order_id)
    references public.order_items (id, order_id) on delete cascade,
  constraint order_items_item_has_no_parent check (line_kind <> 'item' or parent_item_id is null)
);
create index order_items_order_id_user_id_idx on public.order_items (order_id, user_id);
create index order_items_source_invoice_id_user_id_idx
  on public.order_items (source_invoice_id, order_id, user_id);
create index order_items_parent_item_id_idx on public.order_items (parent_item_id, order_id);
create index order_items_user_id_idx on public.order_items (user_id);

create table public.order_charges (
  id uuid primary key default gen_random_uuid(),
  order_id uuid not null,
  user_id uuid not null references auth.users (id) on delete cascade,
  source_invoice_id uuid not null,
  kind public.charge_kind not null,
  label_raw text not null,
  amount bigint not null,
  tax_component public.tax_component,
  tax_rate_bp integer check (tax_rate_bp between 0 and 10000),
  taxed_charge_kind public.charge_kind,
  discount_funder public.discount_funder,
  created_at timestamptz not null default now(),
  constraint order_charges_order_fk foreign key (order_id, user_id)
    references public.orders (id, user_id) on delete cascade,
  constraint order_charges_source_invoice_fk foreign key (source_invoice_id, order_id, user_id)
    references public.invoices (id, order_id, user_id) on delete no action,
  constraint order_charges_discount_not_positive check (kind <> 'discount' or amount <= 0),
  constraint order_charges_tax_fields_only_on_tax check (
    kind = 'tax' or (tax_component is null and tax_rate_bp is null and taxed_charge_kind is null)
  ),
  constraint order_charges_funder_only_on_discount
    check (kind = 'discount' or discount_funder is null)
);
create index order_charges_order_id_user_id_idx on public.order_charges (order_id, user_id);
create index order_charges_source_invoice_id_user_id_idx
  on public.order_charges (source_invoice_id, order_id, user_id);
create index order_charges_user_id_idx on public.order_charges (user_id);

-- "Something's wrong" reports; feeds the accuracy dataset.
create table public.parse_feedback (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  invoice_id uuid not null,
  field_path text,
  note text check (char_length(note) <= 2000),
  status public.feedback_status not null default 'open',
  created_at timestamptz not null default now(),
  constraint parse_feedback_invoice_fk foreign key (invoice_id, user_id)
    references public.invoices (id, user_id) on delete cascade
);
create index parse_feedback_invoice_id_user_id_idx on public.parse_feedback (invoice_id, user_id);
create index parse_feedback_user_id_idx on public.parse_feedback (user_id);

-- Audit trail for the right to correction: one row per changed field.
create table public.order_corrections (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  order_id uuid not null,
  field_path text not null check (field_path <> ''),
  old_value jsonb,
  new_value jsonb,
  at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  constraint order_corrections_order_fk foreign key (order_id, user_id)
    references public.orders (id, user_id) on delete cascade
);
create index order_corrections_order_id_user_id_idx
  on public.order_corrections (order_id, user_id);
create index order_corrections_user_id_idx on public.order_corrections (user_id);

-- First-party analytics; no personal data in props (spec 7.9).
create table public.events (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  name text not null check (name ~ '^[a-z][a-z0-9_]{0,63}$'),
  props jsonb not null default '{}' check (jsonb_typeof(props) = 'object'),
  at timestamptz not null default now(),
  created_at timestamptz not null default now()
);
create index events_user_id_at_idx on public.events (user_id, at);

-- Postgres-backed rate limits, one window per user and bucket.
create table public.rate_limits (
  user_id uuid not null references auth.users (id) on delete cascade,
  bucket text not null check (bucket <> ''),
  window_start timestamptz not null,
  count integer not null check (count >= 0),
  created_at timestamptz not null default now(),
  primary key (user_id, bucket)
);

-- ---------------------------------------------------------------------------------------
-- Tables that outlive the account (no foreign key to auth.users)

-- Proof of consent and deletion, pseudonymous (HMAC of the normalised email). Kept 3 years;
-- append-only (trigger in a later migration).
create table public.consent_audit (
  id uuid primary key default gen_random_uuid(),
  subject_hash public.sha256_hex not null,
  hmac_key_id text not null,
  notice_version text not null,
  age_confirmed boolean not null,
  granted_at timestamptz not null,
  withdrawn_at timestamptz,
  account_deleted_at timestamptz,
  created_at timestamptz not null default now()
);
create index consent_audit_subject_hash_idx on public.consent_audit (subject_hash);

-- Exports, deletes, auth failures and rejected PDFs; kept 1 year.
create table public.security_events (
  id uuid primary key default gen_random_uuid(),
  subject_hash public.sha256_hex,
  event text not null check (event ~ '^[a-z][a-z0-9_]{0,63}$'),
  request_id text,
  at timestamptz not null default now(),
  created_at timestamptz not null default now()
);
create index security_events_at_idx on public.security_events (at);
