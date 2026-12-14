-- Bounds on the shared merchant names (M2b Task 7 review, ruling R21). Defence in depth for
-- the API's rule in api/src/app/db/merchants.py: a published name is read by every signed-in
-- user and is never overwritten, so it must not carry kilobytes of text or characters that are
-- invisible or reorder text. Pinned by supabase/tests/006_merchant_names_test.sql.
--
-- public.merchant_name: 1 to 100 characters, none of them in Unicode categories Cc, Cf, Co, Zl
-- or Zp. The ranges are those of Unicode 15.1 (Python 3.13's unicodedata, which the API's rule
-- uses); NUL is left out because Postgres text cannot hold it. The API also refuses Cs and Cn,
-- which a regex cannot express (a surrogate cannot occur in UTF-8 text at all).
--
-- One domain for both columns, so the two bounds cannot drift apart. A domain needs no grant
-- for reading or writing its columns, and PUBLIC holds no USAGE on new types (default
-- privileges, 20261208063233_roles_and_default_privileges.sql).
create domain public.merchant_name as text
  check (value ~ '^[^\x01-\x1f\x7f-\x9f\xad\u0600-\u0605\u061c\u06dd\u070f\u0890-\u0891\u08e2\u180e\u200b-\u200f\u2028-\u202e\u2060-\u2064\u2066-\u206f\ue000-\uf8ff\ufeff\ufff9-\ufffb\U000110bd\U000110cd\U00013430-\U0001343f\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0001\U000e0020-\U000e007f\U000f0000-\U000ffffd\U00100000-\U0010fffd]{1,100}$');

comment on domain public.merchant_name is
  'A shared merchant name: 1-100 characters, no Cc, Cf, Co, Zl or Zp characters (R21).';

-- Changing a column's type to a domain rewrites the table: each ALTER below rewrites its table
-- and checks every row under an ACCESS EXCLUSIVE lock. Both tables hold no hosted data yet, so
-- the rewrite is cheap now.
alter table public.merchants
  alter column name_raw type public.merchant_name;

alter table public.merchant_name_reports
  alter column name_normalised type public.merchant_name;
