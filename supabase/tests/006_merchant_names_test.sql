-- The bounds on shared merchant names (20261213130000_merchant_name_checks.sql, ruling R21):
-- merchants.name_raw and merchant_name_reports.name_normalised are public.merchant_name, 1 to
-- 100 characters with no Cc, Cf, Co, Zl or Zp character. api/tests/db/test_merchants.py
-- checks every code point of those categories; this file pins the shape and a sample.
begin;

-- `supabase test db` installs pgTAP; this line only makes the file runnable on its own.
set local client_min_messages = warning;
create extension if not exists pgtap with schema extensions;

select plan(20);

-- ---------------------------------------------------------------------------------------
-- Shape (4 tests).
select has_domain('public', 'merchant_name', 'the merchant_name domain exists');
select col_type_is(
  'public', 'merchants', 'name_raw', 'public', 'merchant_name',
  'merchants.name_raw is a merchant_name'
);
select col_type_is(
  'public', 'merchant_name_reports', 'name_normalised', 'public', 'merchant_name',
  'merchant_name_reports.name_normalised is a merchant_name'
);
select ok(
  not has_type_privilege('anon', 'public.merchant_name', 'USAGE')
    and not has_type_privilege('authenticated', 'public.merchant_name', 'USAGE'),
  'no client role holds USAGE on merchant_name'
);

insert into auth.users (id, email)
values ('66666666-6666-4666-8666-666666666666', 'names-a@example.test');
insert into public.merchants (id, platform, gstin)
values ('77777777-7777-4777-8777-777777777777', 'zomato', '08ABCDE1234F1Z5');

-- ---------------------------------------------------------------------------------------
-- merchants.name_raw (12 tests).
select lives_ok(
  $$update public.merchants set name_raw = 'Biryani Blues'
    where id = '77777777-7777-4777-8777-777777777777'$$,
  'name_raw: a plain name'
);
select lives_ok(
  $$update public.merchants set name_raw = 'Caf' || chr(233) || ' ' || chr(2325) || chr(2366)
    where id = '77777777-7777-4777-8777-777777777777'$$,
  'name_raw: accented and Devanagari letters'
);
select lives_ok(
  $$update public.merchants set name_raw = repeat('x', 100)
    where id = '77777777-7777-4777-8777-777777777777'$$,
  'name_raw: 100 characters'
);
select lives_ok(
  $$update public.merchants set name_raw = null
    where id = '77777777-7777-4777-8777-777777777777'$$,
  'name_raw: null (not published yet)'
);

-- Each refused name, as (description, expression). 8 tests.
select throws_ok(
  format(
    $$update public.merchants set name_raw = %s
      where id = '77777777-7777-4777-8777-777777777777'$$,
    expression
  ),
  '23514',
  null,
  'name_raw refuses ' || description
)
from (
  values
    ('101 characters', $$repeat('x', 101)$$),
    ('an empty name', $$''$$),
    ('a control character (Cc)', $$'Cafe' || chr(7) || 'Mocha'$$),
    ('a bidi override (Cf)', $$'Cafe' || chr(8238) || 'Mocha'$$),
    ('a zero-width joiner (Cf)', $$'Cafe' || chr(8205) || 'Mocha'$$),
    ('a tag character outside the BMP (Cf)', $$'Cafe' || chr(917569) || 'Mocha'$$),
    ('a private-use character (Co)', $$'Cafe' || chr(57344) || 'Mocha'$$),
    ('a line separator (Zl)', $$'Cafe' || chr(8232) || 'Mocha'$$)
) as refused (description, expression);

-- ---------------------------------------------------------------------------------------
-- merchant_name_reports.name_normalised (4 tests).
select lives_ok(
  $$insert into public.merchant_name_reports (merchant_id, user_id, name_normalised)
    values ('77777777-7777-4777-8777-777777777777', '66666666-6666-4666-8666-666666666666',
            repeat('x', 100))$$,
  'name_normalised: 100 characters'
);
select throws_ok(
  $$update public.merchant_name_reports set name_normalised = repeat('x', 101)
    where user_id = '66666666-6666-4666-8666-666666666666'$$,
  '23514',
  null,
  'name_normalised refuses 101 characters'
);
select throws_ok(
  $$update public.merchant_name_reports set name_normalised = 'cafe' || chr(8203) || 'mocha'
    where user_id = '66666666-6666-4666-8666-666666666666'$$,
  '23514',
  null,
  'name_normalised refuses a zero-width space (Cf)'
);
select throws_ok(
  $$update public.merchant_name_reports set name_normalised = ''
    where user_id = '66666666-6666-4666-8666-666666666666'$$,
  '23514',
  null,
  'name_normalised refuses an empty name'
);

select * from finish();
rollback;
