-- Orders by email (*_orders_by_email.sql):
-- * `public.invoices.file_kind` says whether the stored file is a PDF (the default) or an email;
-- * `public.inbound_addresses` holds one secret word a profile, as a hash no two accounts share;
-- * the link to confirm is one of Google's mail and always has an end;
-- * deleting the profile removes the address.
begin;

-- `supabase test db` installs pgTAP; this line only makes the file runnable on its own.
set local client_min_messages = warning;
create extension if not exists pgtap with schema extensions;

select plan(12);

select enum_has_labels('public', 'file_kind', array['pdf', 'email'], 'a file is a PDF or an email');
select col_not_null('public', 'invoices', 'file_kind', 'every invoice says what its file is');
select col_default_is('public', 'invoices', 'file_kind', 'pdf', 'a file is a PDF unless said');

select columns_are(
  'public', 'inbound_addresses',
  array['user_id', 'word_hash', 'created_at', 'last_order_at', 'confirm_url', 'confirm_until'],
  'inbound_addresses has exactly its six columns'
);
select col_is_pk('public', 'inbound_addresses', 'user_id', 'one address an account');

insert into auth.users (id, email) values
  ('11111111-1111-4111-8111-111111111111', 'a@example.com'),
  ('22222222-2222-4222-8222-222222222222', 'b@example.com');
insert into public.profiles (id) values
  ('11111111-1111-4111-8111-111111111111'), ('22222222-2222-4222-8222-222222222222');

select lives_ok(
  $$insert into public.inbound_addresses (user_id, word_hash, confirm_url, confirm_until)
    values ('11111111-1111-4111-8111-111111111111', repeat('a', 64),
      'https://mail-settings.google.com/mail/vf-abc', now() + interval '1 day')$$,
  'an address with a link to confirm is taken'
);
select throws_ok(
  $$insert into public.inbound_addresses (user_id, word_hash)
    values ('22222222-2222-4222-8222-222222222222', repeat('a', 64))$$,
  '23505', null, 'two accounts cannot share a word'
);
select throws_ok(
  $$insert into public.inbound_addresses (user_id, word_hash)
    values ('22222222-2222-4222-8222-222222222222', 'the-word-itself')$$,
  '23514', null, 'only a hash is taken, never the word'
);
select throws_ok(
  $$update public.inbound_addresses set confirm_url = 'https://mail.google.com.example.com/mail/vf'$$,
  '23514', null, 'a link that does not lead to Google is refused'
);
select throws_ok(
  $$update public.inbound_addresses set confirm_url = 'http://mail.google.com/mail/vf-abc'$$,
  '23514', null, 'a link without TLS is refused'
);
select throws_ok(
  $$update public.inbound_addresses set confirm_until = null$$,
  '23514', null, 'a link to confirm always has an end'
);

delete from public.profiles where id = '11111111-1111-4111-8111-111111111111';
select is_empty('select 1 from public.inbound_addresses', 'the address goes with the profile');

select * from finish();
rollback;
