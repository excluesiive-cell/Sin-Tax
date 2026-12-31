-- =====================================================================
--  SIN TAX: the database behind accounts, friends' sales and The Hideout
--  Supabase > SQL Editor > New query > paste all of this > Run. Safe to run again: it never deletes anything you have.
--  It is all or nothing: if any line fails, nothing is changed.
--
--  To make yourself the admin afterwards (after you signed up in the app), run this one line with your own name:
--      update public.profiles set role = 'admin' where name = 'YOUR-NAME';
-- =====================================================================
begin;

-- Helpers live in "private": the app's web address can't reach that part, only the rules below use it.
create schema if not exists private;

-- ---------- people ----------
create table if not exists public.profiles (
  id         uuid primary key references auth.users (id) on delete cascade,
  name       text not null check (name ~ '^[A-Za-z0-9_-]{3,20}$'),
  bio        text not null default '' check (char_length(bio) <= 300),
  build      text not null default '' check (char_length(build) <= 60),
  picture    text check (picture ~ '^[0-9a-f-]{36}/[0-9a-z]{8,40}\.webp$' and split_part(picture, '/', 1) = id::text),
  role       text not null default 'member' check (role in ('member', 'mod', 'admin')),
  banned     boolean not null default false,
  guild      bigint,
  lv         smallint check (lv between 1 and 99),
  xp         integer check (xp between 0 and 50000000),
  medals     jsonb check (jsonb_typeof(medals) = 'object' and octet_length(medals::text) <= 400),
  seen_at    timestamptz,
  created_at timestamptz not null default now()
);
create unique index if not exists profiles_name on public.profiles (lower(name));

create table if not exists public.friendships (
  id         bigint generated always as identity primary key,
  requester  uuid not null references public.profiles (id) on delete cascade,
  addressee  uuid not null references public.profiles (id) on delete cascade,
  status     text not null default 'asked' check (status in ('asked', 'accepted')),
  created_at timestamptz not null default now(),
  check (requester <> addressee)
);
create unique index if not exists friendships_pair on public.friendships (least(requester, addressee), greatest(requester, addressee));
create index if not exists friendships_to on public.friendships (addressee);
create index if not exists friendships_from on public.friendships (requester);

create table if not exists public.blocks (
  blocker    uuid not null references public.profiles (id) on delete cascade,
  blocked    uuid not null references public.profiles (id) on delete cascade,
  created_at timestamptz not null default now(),
  primary key (blocker, blocked),
  check (blocker <> blocked)
);
create index if not exists blocks_blocked on public.blocks (blocked);

-- ---------- sales (only you and accepted friends) ----------
create table if not exists public.sales (
  user_id uuid not null default auth.uid() references public.profiles (id) on delete cascade,
  key     text not null check (key ~ '^[0-9a-f]{24}$'),
  title   text not null check (char_length(title) between 1 and 120),
  price   text not null check (char_length(price) between 1 and 40),
  divine  numeric not null check (divine >= 0 and divine < 1000000000),
  sold_at timestamptz not null,
  league  text not null default '' check (char_length(league) <= 60),
  lucky   boolean not null default false,
  primary key (user_id, key)
);
create index if not exists sales_when on public.sales (user_id, sold_at desc);

-- ---------- builds people share, and the characters on their profile (12 each) ----------
create table if not exists public.builds (
  id         bigint generated always as identity primary key,
  owner      uuid not null default auth.uid() references public.profiles (id) on delete cascade,
  title      text not null check (char_length(btrim(title)) between 1 and 100),
  ascend     text not null default '' check (char_length(ascend) <= 40),
  level      smallint check (level between 1 and 100),
  author     text not null default '' check (char_length(author) <= 40),
  link       text check (link ~ '^https://' and char_length(link) <= 300),
  data       jsonb not null check (jsonb_typeof(data) = 'object' and octet_length(data::text) <= 40000),
  on_profile boolean not null default false,
  created_at timestamptz not null default now()
);
create index if not exists builds_owner on public.builds (owner, created_at desc);
create index if not exists builds_when on public.builds (created_at desc);

-- ---------- The Hideout: posts, comments, gratz ----------
create table if not exists public.posts (
  id         bigint generated always as identity primary key,
  author     uuid not null default auth.uid() references public.profiles (id) on delete cascade,
  board      text not null default 'general' check (board in ('general', 'loot', 'trading', 'builds', 'crafting', 'party', 'help')),
  body       text not null default '' check (char_length(body) <= 4000),
  item       text check (char_length(item) between 1 and 120),
  price      text check (char_length(price) between 1 and 40),
  picture    text check (picture ~ '^[0-9a-f-]{36}/[0-9a-z]{8,40}\.webp$' and split_part(picture, '/', 1) = author::text),
  build      bigint references public.builds (id) on delete cascade,
  pinned     boolean not null default false,
  gratz      integer not null default 0,
  replies    integer not null default 0,
  created_at timestamptz not null default now(),
  edited_at  timestamptz,
  check (btrim(body) <> '' or item is not null or picture is not null or build is not null)
);
create index if not exists posts_when on public.posts (created_at desc);
create index if not exists posts_board on public.posts (board, created_at desc);
create index if not exists posts_build on public.posts (build);
create index if not exists posts_author on public.posts (author, created_at desc);

create table if not exists public.comments (
  id         bigint generated always as identity primary key,
  post_id    bigint not null references public.posts (id) on delete cascade,
  author     uuid not null default auth.uid() references public.profiles (id) on delete cascade,
  body       text not null check (char_length(btrim(body)) between 1 and 1000),
  created_at timestamptz not null default now()
);
create index if not exists comments_post on public.comments (post_id, id);
create index if not exists comments_author on public.comments (author, created_at desc);

create table if not exists public.gratz (
  post_id    bigint not null references public.posts (id) on delete cascade,
  user_id    uuid not null default auth.uid() references public.profiles (id) on delete cascade,
  created_at timestamptz not null default now(),
  primary key (post_id, user_id)
);
create index if not exists gratz_user on public.gratz (user_id);

-- ---------- private messages (friends only) ----------
create table if not exists public.messages (
  id         bigint generated always as identity primary key,
  sender     uuid not null default auth.uid() references public.profiles (id) on delete cascade,
  recipient  uuid not null references public.profiles (id) on delete cascade,
  body       text not null check (char_length(btrim(body)) between 1 and 2000),
  read_at    timestamptz,
  created_at timestamptz not null default now(),
  check (sender <> recipient)
);
create index if not exists messages_from on public.messages (sender, recipient, id desc);
create index if not exists messages_to on public.messages (recipient, sender, id desc);
create index if not exists messages_unread on public.messages (recipient) where read_at is null;

-- ---------- guilds (one per person, like in the game) ----------
create table if not exists public.guilds (
  id         bigint generated always as identity primary key,
  name       text not null check (char_length(btrim(name)) between 3 and 32),
  tag        text not null check (tag ~ '^[A-Z0-9]{2,6}$'),
  color      text not null default '#a78bfa' check (color ~ '^#[0-9a-f]{6}$'),
  about      text not null default '' check (char_length(about) <= 1000),
  joining    text not null default 'ask' check (joining in ('open', 'ask', 'closed')),
  members    integer not null default 0,
  created_at timestamptz not null default now()
);
create unique index if not exists guilds_name on public.guilds (lower(btrim(name)));
create unique index if not exists guilds_tag on public.guilds (tag);
do $$ begin
  if not exists (select 1 from pg_constraint where conname = 'profiles_guild_fkey') then
    alter table public.profiles add constraint profiles_guild_fkey foreign key (guild) references public.guilds (id) on delete set null;
  end if;
end $$;
create index if not exists profiles_guild on public.profiles (guild);

create table if not exists public.guild_members (
  guild_id  bigint not null references public.guilds (id) on delete cascade,
  user_id   uuid not null references public.profiles (id) on delete cascade,
  role      text not null default 'member' check (role in ('leader', 'officer', 'member')),
  status    text not null default 'asked' check (status in ('in', 'asked')),
  joined_at timestamptz not null default now(),
  primary key (guild_id, user_id),
  check (status = 'in' or role = 'member')
);
create unique index if not exists guild_members_one on public.guild_members (user_id) where status = 'in';
create unique index if not exists guild_members_leader on public.guild_members (guild_id) where role = 'leader';
create index if not exists guild_members_user on public.guild_members (user_id);

create table if not exists public.guild_messages (
  id         bigint generated always as identity primary key,
  guild_id   bigint not null references public.guilds (id) on delete cascade,
  author     uuid not null default auth.uid() references public.profiles (id) on delete cascade,
  body       text not null check (char_length(btrim(body)) between 1 and 1000),
  created_at timestamptz not null default now()
);
create index if not exists guild_messages_guild on public.guild_messages (guild_id, id desc);
create index if not exists guild_messages_author on public.guild_messages (author, created_at desc);

-- ---------- notifications, reports ----------
create table if not exists public.notifications (
  id         bigint generated always as identity primary key,
  user_id    uuid not null references public.profiles (id) on delete cascade,
  actor      uuid not null references public.profiles (id) on delete cascade,
  kind       text not null check (kind in ('comment', 'thread', 'gratz', 'friend_ask', 'friend_yes', 'guild_ask', 'guild_yes')),
  post_id    bigint references public.posts (id) on delete cascade,
  snippet    text check (char_length(snippet) <= 140),
  read_at    timestamptz,
  created_at timestamptz not null default now()
);
create index if not exists notifications_user on public.notifications (user_id, id desc);
create index if not exists notifications_unread on public.notifications (user_id) where read_at is null;
create index if not exists notifications_actor on public.notifications (actor);
create index if not exists notifications_post on public.notifications (post_id);

create table if not exists public.reports (
  id         bigint generated always as identity primary key,
  reporter   uuid not null references public.profiles (id) on delete cascade,
  about      uuid not null references public.profiles (id) on delete cascade,
  kind       text not null check (kind in ('post', 'comment', 'message', 'guild_message', 'person', 'build')),
  target     bigint,
  copy       text not null default '' check (char_length(copy) <= 4000),
  why        text not null check (char_length(btrim(why)) between 3 and 300),
  created_at timestamptz not null default now()
);
create index if not exists reports_about on public.reports (about);
create index if not exists reports_reporter on public.reports (reporter, created_at desc);

-- =====================================================================
--  Who is asking? (used by the rules)
-- =====================================================================
-- two-step sign-in: once someone turned it on, a session without the 6-digit code gets nothing at all
create or replace function private.ok() returns boolean language sql stable security definer set search_path = '' as $$
  select auth.uid() is not null and (coalesce(auth.jwt() ->> 'aal', '') = 'aal2'
     or not exists (select 1 from auth.mfa_factors f where f.user_id = auth.uid() and f.status = 'verified')) $$;
create or replace function private.may_write() returns boolean language sql stable security definer set search_path = '' as $$
  select private.ok() and exists (select 1 from public.profiles p where p.id = auth.uid() and not p.banned) $$;
create or replace function private.is_mod() returns boolean language sql stable security definer set search_path = '' as $$
  select private.ok() and exists (select 1 from public.profiles p where p.id = auth.uid() and not p.banned and p.role in ('mod', 'admin')) $$;
create or replace function private.blocked(other uuid) returns boolean language sql stable security definer set search_path = '' as $$
  select exists (select 1 from public.blocks b where (b.blocker = auth.uid() and b.blocked = other) or (b.blocker = other and b.blocked = auth.uid())) $$;
create or replace function private.friend(other uuid) returns boolean language sql stable security definer set search_path = '' as $$
  select exists (select 1 from public.friendships f where f.status = 'accepted' and least(f.requester, f.addressee) = least(auth.uid(), other) and greatest(f.requester, f.addressee) = greatest(auth.uid(), other)) $$;
create or replace function private.my_guild() returns bigint language sql stable security definer set search_path = '' as $$
  select m.guild_id from public.guild_members m where m.user_id = auth.uid() and m.status = 'in' $$;
create or replace function private.my_rank() returns integer language sql stable security definer set search_path = '' as $$
  select coalesce((select case m.role when 'leader' then 3 when 'officer' then 2 else 1 end from public.guild_members m where m.user_id = auth.uid() and m.status = 'in'), 0) $$;
create or replace function private.need() returns void language plpgsql stable security definer set search_path = '' as $$
begin
  if not private.ok() then raise exception 'Sign in first.'; end if;
  if not private.may_write() then raise exception 'Your account can''t do that right now.'; end if;
end $$;
create or replace function private.room_for_file() returns boolean language sql stable security definer set search_path = '' as $$
  select (select count(*) from storage.objects o where o.bucket_id = 'media' and (storage.foldername(o.name))[1] = auth.uid()::text) < 300 $$;

-- =====================================================================
--  Things that happen by themselves
-- =====================================================================
-- a new account gets its profile. A taken name stops the sign-up, so nobody ends up with a name they didn't pick.
create or replace function private.new_user() returns trigger language plpgsql security definer set search_path = '' as $$
declare n text := new.raw_user_meta_data ->> 'name';
begin
  if n is null or n !~ '^[A-Za-z0-9_-]{3,20}$' then n := 'exile_' || substr(replace(new.id::text, '-', ''), 1, 12); end if;
  insert into public.profiles (id, name) values (new.id, n);
  return new;
end $$;
create or replace trigger sintax_new_user after insert on auth.users for each row execute function private.new_user();

-- not too much at once: arguments are the most per hour and the column with the author
create or replace function private.slow() returns trigger language plpgsql security definer set search_path = '' as $$
declare n integer;
begin
  execute format('select count(*) from public.%I where %I = $1 and created_at > now() - interval ''1 hour''', tg_table_name, tg_argv[1]) into n using auth.uid();
  if n >= tg_argv[0]::integer then raise exception 'That''s a lot in one hour. Take a short break.'; end if;
  return new;
end $$;
drop trigger if exists slow on public.posts;           create trigger slow before insert on public.posts           for each row execute function private.slow('20', 'author');
drop trigger if exists slow on public.builds;          create trigger slow before insert on public.builds          for each row execute function private.slow('20', 'owner');
drop trigger if exists slow on public.comments;        create trigger slow before insert on public.comments        for each row execute function private.slow('90', 'author');
drop trigger if exists slow on public.messages;        create trigger slow before insert on public.messages        for each row execute function private.slow('400', 'sender');
drop trigger if exists slow on public.guild_messages;  create trigger slow before insert on public.guild_messages  for each row execute function private.slow('400', 'author');
drop trigger if exists slow on public.reports;         create trigger slow before insert on public.reports         for each row execute function private.slow('20', 'reporter');

create or replace function private.characters_cap() returns trigger language plpgsql security definer set search_path = '' as $$
begin
  if new.on_profile then
    perform pg_advisory_xact_lock(hashtextextended(new.owner::text, 12));     -- one at a time per person, so two at once can't slip past
    if (select count(*) from public.builds b where b.owner = new.owner and b.on_profile) >= 12 then raise exception 'Your profile has room for 12 characters. Remove one first.'; end if;
  end if;
  return new;
end $$;
drop trigger if exists characters on public.builds; create trigger characters before insert on public.builds for each row execute function private.characters_cap();

create or replace function private.sales_cap() returns trigger language plpgsql security definer set search_path = '' as $$
begin
  if (select count(*) from public.sales s where s.user_id = auth.uid()) > 3000 then raise exception 'That is more sales than can be shared.'; end if;
  return null;
end $$;
drop trigger if exists cap on public.sales; create trigger cap after insert on public.sales for each statement execute function private.sales_cap();

create or replace function private.edited() returns trigger language plpgsql set search_path = '' as $$
begin if new.body is distinct from old.body then new.edited_at := now(); end if; return new; end $$;
drop trigger if exists edited on public.posts; create trigger edited before update on public.posts for each row execute function private.edited();

-- one notification, unless it is about yourself or one of you blocked the other. Old ones clear themselves.
create or replace function private.tell(who uuid, by_ uuid, what text, post bigint, say text) returns void language plpgsql security definer set search_path = '' as $$
begin
  if who is null or by_ is null or who = by_ or exists (select 1 from public.blocks b where (b.blocker = who and b.blocked = by_) or (b.blocker = by_ and b.blocked = who)) then return; end if;
  delete from public.notifications n where n.user_id = who and (n.created_at < now() - interval '60 days' or (what in ('gratz', 'friend_ask', 'guild_ask') and n.actor = by_ and n.kind = what and n.post_id is not distinct from post));
  insert into public.notifications (user_id, actor, kind, post_id, snippet) values (who, by_, what, post, nullif(left(btrim(regexp_replace(coalesce(say, ''), '\s+', ' ', 'g')), 140), ''));
end $$;

create or replace function private.on_comment() returns trigger language plpgsql security definer set search_path = '' as $$
declare a uuid; u uuid;
begin
  update public.posts p set replies = (select count(*) from public.comments c where c.post_id = p.id) where p.id = coalesce(new.post_id, old.post_id);
  if tg_op = 'INSERT' then
    select p.author into a from public.posts p where p.id = new.post_id;
    perform private.tell(a, new.author, 'comment', new.post_id, new.body);
    for u in select distinct c.author from public.comments c where c.post_id = new.post_id and c.author not in (a, new.author) limit 50 loop perform private.tell(u, new.author, 'thread', new.post_id, new.body); end loop;
  end if;
  return null;
end $$;
drop trigger if exists hideout on public.comments; create trigger hideout after insert or delete on public.comments for each row execute function private.on_comment();

create or replace function private.on_gratz() returns trigger language plpgsql security definer set search_path = '' as $$
declare a uuid; t text;
begin
  update public.posts p set gratz = (select count(*) from public.gratz g where g.post_id = p.id) where p.id = coalesce(new.post_id, old.post_id);
  if tg_op = 'INSERT' then
    select p.author, coalesce(p.item, p.body) into a, t from public.posts p where p.id = new.post_id; perform private.tell(a, new.user_id, 'gratz', new.post_id, t);
  else delete from public.notifications n where n.kind = 'gratz' and n.post_id = old.post_id and n.actor = old.user_id; end if;
  return null;
end $$;
drop trigger if exists hideout on public.gratz; create trigger hideout after insert or delete on public.gratz for each row execute function private.on_gratz();

create or replace function private.on_friend() returns trigger language plpgsql security definer set search_path = '' as $$
begin
  if tg_op = 'INSERT' then perform private.tell(new.addressee, new.requester, 'friend_ask', null, null);
  else
    delete from public.notifications n where n.kind = 'friend_ask' and n.user_id = old.addressee and n.actor = old.requester;
    if tg_op = 'UPDATE' then perform private.tell(new.requester, new.addressee, 'friend_yes', null, null); end if;
  end if;
  return null;
end $$;
drop trigger if exists hideout on public.friendships; create trigger hideout after insert or update or delete on public.friendships for each row execute function private.on_friend();

-- keeps the guild on each profile and the member count right. A guild whose leader is gone goes to the longest-serving officer, else member; an empty guild is removed.
create or replace function private.on_member() returns trigger language plpgsql security definer set search_path = '' as $$
declare u uuid := coalesce(new.user_id, old.user_id); g bigint := coalesce(new.guild_id, old.guild_id); heir uuid;
begin
  update public.profiles p set guild = (select m.guild_id from public.guild_members m where m.user_id = u and m.status = 'in') where p.id = u;
  update public.guilds x set members = (select count(*) from public.guild_members m where m.guild_id = g and m.status = 'in') where x.id = g;
  if tg_op = 'DELETE' and old.role = 'leader' and exists (select 1 from public.guilds x where x.id = g) and not exists (select 1 from public.guild_members m where m.guild_id = g and m.role = 'leader') then
    select m.user_id into heir from public.guild_members m where m.guild_id = g and m.status = 'in' order by (m.role = 'officer') desc, m.joined_at limit 1;
    if heir is null then delete from public.guilds x where x.id = g; else update public.guild_members m set role = 'leader' where m.guild_id = g and m.user_id = heir; end if;
  end if;
  return null;
end $$;
drop trigger if exists hideout on public.guild_members; create trigger hideout after insert or update or delete on public.guild_members for each row execute function private.on_member();

-- =====================================================================
--  What the app can ask for. Each one checks who is asking.
-- =====================================================================
create or replace function public.name_free(wanted text) returns boolean language sql stable security definer set search_path = '' as $$
  select coalesce(wanted ~ '^[A-Za-z0-9_-]{3,20}$', false) and not exists (select 1 from public.profiles p where lower(p.name) = lower(wanted)) $$;

create or replace function public.add_friend(friend_name text) returns text language plpgsql security definer set search_path = '' as $$
declare them uuid; f public.friendships;
begin
  perform private.need();
  select p.id into them from public.profiles p where lower(p.name) = lower(btrim(friend_name)) and not p.banned;
  if them is null or (them <> auth.uid() and private.blocked(them)) then return 'nobody'; end if;
  if them = auth.uid() then return 'self'; end if;
  select * into f from public.friendships x where least(x.requester, x.addressee) = least(auth.uid(), them) and greatest(x.requester, x.addressee) = greatest(auth.uid(), them);
  if f.id is not null then
    if f.status = 'asked' and f.addressee = auth.uid() then update public.friendships x set status = 'accepted' where x.id = f.id; return 'friends'; end if;
    return 'already';
  end if;
  if (select count(*) from public.friendships x where x.requester = auth.uid() and x.status = 'asked') >= 50 then return 'full'; end if;
  insert into public.friendships (requester, addressee) values (auth.uid(), them) on conflict do nothing;
  return 'asked';
end $$;

create or replace function public.accept_friend(friendship bigint) returns void language plpgsql security definer set search_path = '' as $$
begin
  perform private.need();
  update public.friendships f set status = 'accepted' where f.id = friendship and f.addressee = auth.uid() and f.status = 'asked';
  if not found then raise exception 'That request is gone.'; end if;
end $$;

create or replace function public.block_person(person uuid, turn_on boolean) returns void language plpgsql security definer set search_path = '' as $$
begin
  if not private.ok() then raise exception 'Sign in first.'; end if;
  if person = auth.uid() then raise exception 'That is you.'; end if;
  if turn_on then
    insert into public.blocks (blocker, blocked) values (auth.uid(), person) on conflict do nothing;
    delete from public.friendships f where least(f.requester, f.addressee) = least(auth.uid(), person) and greatest(f.requester, f.addressee) = greatest(auth.uid(), person);
  else delete from public.blocks b where b.blocker = auth.uid() and b.blocked = person; end if;
end $$;

create or replace function public.read_messages(person uuid) returns void language plpgsql security definer set search_path = '' as $$
begin
  if not private.ok() then raise exception 'Sign in first.'; end if;
  update public.messages m set read_at = now() where m.recipient = auth.uid() and m.sender = person and m.read_at is null;
end $$;

-- the newest message with each person. Runs with your own rights, so the rules below decide what it can see.
create or replace function public.inbox() returns table (person uuid, body text, mine boolean, at timestamptz, unread bigint) language sql stable security invoker set search_path = '' as $$
  select distinct on (x.other) x.other, x.body, x.sender = auth.uid(), x.created_at, count(*) filter (where x.recipient = auth.uid() and x.read_at is null) over (partition by x.other)
  from (select m.*, case when m.sender = auth.uid() then m.recipient else m.sender end as other from public.messages m where m.sender = auth.uid() or m.recipient = auth.uid()) x
  order by x.other, x.id desc $$;

-- the numbers in the menu, and "online now" if you show it
create or replace function public.pulse(show_online boolean) returns jsonb language plpgsql security definer set search_path = '' as $$
begin
  if not private.ok() then raise exception 'Sign in first.'; end if;
  update public.profiles p set seen_at = case when show_online then now() end where p.id = auth.uid() and (show_online or p.seen_at is not null);
  return jsonb_build_object(
    'notes', (select count(*) from public.notifications n where n.user_id = auth.uid() and n.read_at is null),
    'messages', (select count(*) from public.messages m where m.recipient = auth.uid() and m.read_at is null),
    'asks', (select count(*) from public.friendships f where f.addressee = auth.uid() and f.status = 'asked'),
    'guild', case when private.my_rank() >= 2 then (select count(*) from public.guild_members m where m.guild_id = private.my_guild() and m.status = 'asked') else 0 end,
    'reports', case when private.is_mod() then (select count(*) from public.reports) else 0 end);
end $$;

create or replace function public.read_notes() returns void language plpgsql security definer set search_path = '' as $$
begin
  if not private.ok() then raise exception 'Sign in first.'; end if;
  update public.notifications n set read_at = now() where n.user_id = auth.uid() and n.read_at is null;
end $$;

-- ---------- guilds ----------
create or replace function private.guild_words(g_name text, g_tag text, except_id bigint) returns void language plpgsql stable security definer set search_path = '' as $$
begin
  if coalesce(char_length(btrim(g_name)), 0) not between 3 and 32 then raise exception 'A guild name is 3 to 32 characters.'; end if;
  if coalesce(g_tag, '') !~ '^[A-Z0-9]{2,6}$' then raise exception 'A tag is 2 to 6 letters or numbers.'; end if;
  if exists (select 1 from public.guilds g where lower(btrim(g.name)) = lower(btrim(g_name)) and g.id is distinct from except_id) then raise exception 'That guild name is taken.'; end if;
  if exists (select 1 from public.guilds g where g.tag = g_tag and g.id is distinct from except_id) then raise exception 'That tag is taken.'; end if;
end $$;

create or replace function public.guild_make(g_name text, g_tag text, g_color text, g_about text, g_joining text) returns bigint language plpgsql security definer set search_path = '' as $$
declare g bigint;
begin
  perform private.need();
  if private.my_guild() is not null then raise exception 'You are already in a guild. Leave it first.'; end if;
  perform private.guild_words(g_name, upper(btrim(g_tag)), null);
  insert into public.guilds (name, tag, color, about, joining) values (btrim(g_name), upper(btrim(g_tag)), lower(g_color), btrim(coalesce(g_about, '')), g_joining) returning id into g;
  delete from public.guild_members m where m.user_id = auth.uid() and m.status = 'asked';
  insert into public.guild_members (guild_id, user_id, role, status) values (g, auth.uid(), 'leader', 'in');
  return g;
end $$;

create or replace function public.guild_edit(g_name text, g_tag text, g_color text, g_about text, g_joining text) returns void language plpgsql security definer set search_path = '' as $$
declare g bigint := private.my_guild(); r integer := private.my_rank();
begin
  perform private.need();
  if r < 2 then raise exception 'Only the leader and officers can change the guild.'; end if;
  if r = 3 then
    perform private.guild_words(g_name, upper(btrim(g_tag)), g);
    update public.guilds x set name = btrim(g_name), tag = upper(btrim(g_tag)) where x.id = g;
  end if;
  update public.guilds x set color = lower(g_color), about = btrim(coalesce(g_about, '')), joining = g_joining where x.id = g;
end $$;

create or replace function public.guild_join(which bigint) returns text language plpgsql security definer set search_path = '' as $$
declare g public.guilds; o uuid;
begin
  perform private.need();
  select * into g from public.guilds x where x.id = which for update;
  if g.id is null then raise exception 'That guild is gone.'; end if;
  if private.my_guild() is not null then raise exception 'You are already in a guild. Leave it first.'; end if;
  if g.joining = 'closed' then raise exception 'This guild isn''t taking anyone right now.'; end if;
  if g.joining = 'ask' then
    if (select count(*) from public.guild_members m where m.user_id = auth.uid()) >= 5 then raise exception 'You already asked 5 guilds. Cancel one first.'; end if;
    insert into public.guild_members (guild_id, user_id) values (which, auth.uid()) on conflict do nothing;
    if found then for o in select m.user_id from public.guild_members m where m.guild_id = which and m.role in ('leader', 'officer') loop perform private.tell(o, auth.uid(), 'guild_ask', null, g.name); end loop; end if;
    return 'asked';
  end if;
  if g.members >= 250 then raise exception 'This guild is full.'; end if;
  delete from public.guild_members m where m.user_id = auth.uid() and m.status = 'asked';
  insert into public.guild_members (guild_id, user_id, status) values (which, auth.uid(), 'in');
  return 'in';
end $$;

create or replace function public.guild_answer(person uuid, yes boolean) returns void language plpgsql security definer set search_path = '' as $$
declare g bigint := private.my_guild(); n integer; t text;
begin
  perform private.need();
  if private.my_rank() < 2 then raise exception 'Only the leader and officers can do that.'; end if;
  if not exists (select 1 from public.guild_members m where m.guild_id = g and m.user_id = person and m.status = 'asked') then raise exception 'That request is gone.'; end if;
  if not yes then delete from public.guild_members m where m.guild_id = g and m.user_id = person and m.status = 'asked'; return; end if;
  select x.members, x.name into n, t from public.guilds x where x.id = g for update;
  if n >= 250 then raise exception 'Your guild is full.'; end if;
  if exists (select 1 from public.guild_members m where m.user_id = person and m.status = 'in') then
    delete from public.guild_members m where m.guild_id = g and m.user_id = person and m.status = 'asked'; return;        -- they joined another guild meanwhile
  end if;
  update public.guild_members m set status = 'in', joined_at = now() where m.guild_id = g and m.user_id = person;
  delete from public.guild_members m where m.user_id = person and m.status = 'asked';
  perform private.tell(person, auth.uid(), 'guild_yes', null, t);
end $$;

create or replace function public.guild_leave(which bigint) returns void language plpgsql security definer set search_path = '' as $$
begin
  if not private.ok() then raise exception 'Sign in first.'; end if;
  delete from public.guild_members m where m.guild_id = which and m.user_id = auth.uid();
end $$;

create or replace function public.guild_kick(person uuid) returns void language plpgsql security definer set search_path = '' as $$
declare g bigint := private.my_guild(); r integer := private.my_rank();
begin
  perform private.need();
  delete from public.guild_members m where m.guild_id = g and m.user_id = person and m.status = 'in' and r >= 2 and (case m.role when 'leader' then 3 when 'officer' then 2 else 1 end) < r;
  if not found then raise exception 'You can only remove people below your own rank.'; end if;
end $$;

create or replace function public.guild_rank(person uuid, new_role text) returns void language plpgsql security definer set search_path = '' as $$
declare g bigint := private.my_guild();
begin
  perform private.need();
  if private.my_rank() < 3 then raise exception 'Only the leader can change ranks.'; end if;
  if person = auth.uid() or new_role not in ('leader', 'officer', 'member') or not exists (select 1 from public.guild_members m where m.guild_id = g and m.user_id = person and m.status = 'in') then raise exception 'That didn''t work.'; end if;
  if new_role = 'leader' then update public.guild_members m set role = 'officer' where m.guild_id = g and m.user_id = auth.uid(); end if;
  update public.guild_members m set role = new_role where m.guild_id = g and m.user_id = person;
end $$;

create or replace function public.guild_end() returns void language plpgsql security definer set search_path = '' as $$
begin
  if not private.ok() or private.my_rank() < 3 then raise exception 'Only the leader can do that.'; end if;
  delete from public.guilds g where g.id = private.my_guild();
end $$;

-- ---------- reports and moderation ----------
-- The database copies the reported text itself, and only if you can see it. Moderators can't read private messages, only a copy of the one that was reported.
create or replace function public.report(what text, which bigint, person uuid, reason text) returns void language plpgsql security definer set search_path = '' as $$
declare who uuid; t text := '';
begin
  perform private.need();
  if what = 'post' then select p.author, concat_ws(' · ', nullif(p.body, ''), p.item, p.picture) into who, t from public.posts p where p.id = which and not private.blocked(p.author);
  elsif what = 'comment' then select c.author, c.body into who, t from public.comments c where c.id = which and not private.blocked(c.author);
  elsif what = 'message' then select m.sender, m.body into who, t from public.messages m where m.id = which and m.recipient = auth.uid();
  elsif what = 'guild_message' then select m.author, m.body into who, t from public.guild_messages m where m.id = which and m.guild_id = private.my_guild();
  elsif what = 'build' then select b.owner, concat_ws(' · ', b.title, b.link) into who, t from public.builds b where b.id = which and not private.blocked(b.owner);
  elsif what = 'person' then select p.id, concat_ws(' · ', p.name, nullif(p.bio, ''), nullif(p.build, '')) into who, t from public.profiles p where p.id = person; end if;
  if who is null or who = auth.uid() then raise exception 'That can''t be reported.'; end if;
  insert into public.reports (reporter, about, kind, target, copy, why) values (auth.uid(), who, what, which, left(coalesce(t, ''), 4000), btrim(reason));
end $$;

create or replace function public.ban_person(person uuid, turn_on boolean) returns void language plpgsql security definer set search_path = '' as $$
begin
  if not private.is_mod() then raise exception 'Only moderators can do that.'; end if;
  update public.profiles p set banned = turn_on where p.id = person and p.role = 'member' and p.id <> auth.uid();
  if not found then raise exception 'Moderators can''t be banned from here.'; end if;
end $$;

create or replace function public.pin_post(which bigint, turn_on boolean) returns void language plpgsql security definer set search_path = '' as $$
begin
  if not private.is_mod() then raise exception 'Only moderators can do that.'; end if;
  update public.posts p set pinned = turn_on where p.id = which;
end $$;

create or replace function public.delete_my_account() returns void language plpgsql security definer set search_path = '' as $$
begin
  if not private.ok() then raise exception 'Sign in first.'; end if;
  delete from auth.users u where u.id = auth.uid();
end $$;

-- =====================================================================
--  Rules: who may see and change what. No rule means no.
-- =====================================================================
do $$ declare t text; p record;
begin
  foreach t in array array['profiles', 'friendships', 'blocks', 'sales', 'builds', 'posts', 'comments', 'gratz', 'messages', 'guilds', 'guild_members', 'guild_messages', 'notifications', 'reports'] loop
    for p in select policyname from pg_policies where schemaname = 'public' and tablename = t loop execute format('drop policy %I on public.%I', p.policyname, t); end loop;
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on public.%I from public, anon, authenticated', t);
    -- on top of every other rule: two-step sign-in, once someone turned it on
    execute format('create policy "two-step sign-in" on public.%I as restrictive for all to authenticated using ((select private.ok())) with check ((select private.ok()))', t);
  end loop;
end $$;

create policy "see people"        on public.profiles for select to authenticated using (true);
create policy "edit yourself"     on public.profiles for update to authenticated using (id = (select auth.uid()) and (select private.may_write())) with check (id = (select auth.uid()));
grant select on public.profiles to authenticated;
grant update (bio, build, picture, lv, xp, medals) on public.profiles to authenticated;      -- never the name, role, ban or guild

create policy "your friendships"  on public.friendships for select to authenticated using ((select auth.uid()) in (requester, addressee));
create policy "end a friendship"  on public.friendships for delete to authenticated using ((select auth.uid()) in (requester, addressee));
grant select, delete on public.friendships to authenticated;

create policy "your blocks"       on public.blocks for select to authenticated using (blocker = (select auth.uid()));
grant select on public.blocks to authenticated;

create policy "your sales, and friends' sales" on public.sales for select to authenticated using (user_id = (select auth.uid()) or private.friend(user_id));
create policy "share your sales"  on public.sales for insert to authenticated with check (user_id = (select auth.uid()) and (select private.may_write()));
create policy "change your sales" on public.sales for update to authenticated using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()) and (select private.may_write()));
create policy "remove your sales" on public.sales for delete to authenticated using (user_id = (select auth.uid()));
grant select, insert, update, delete on public.sales to authenticated;

create policy "read builds"       on public.builds for select to authenticated using (not private.blocked(owner) or (select private.is_mod()));
create policy "share builds"      on public.builds for insert to authenticated with check (owner = (select auth.uid()) and (select private.may_write()));
create policy "delete builds"     on public.builds for delete to authenticated using (owner = (select auth.uid()) or (select private.is_mod()));
grant select, delete on public.builds to authenticated;
grant insert (title, ascend, level, author, link, data, on_profile) on public.builds to authenticated;

create policy "read posts"        on public.posts for select to authenticated using (not private.blocked(author) or (select private.is_mod()));
create policy "write posts"       on public.posts for insert to authenticated with check (author = (select auth.uid()) and (select private.may_write()) and (posts.build is null or exists (select 1 from public.builds b where b.id = posts.build)));
create policy "edit your posts"   on public.posts for update to authenticated using (author = (select auth.uid()) and (select private.may_write())) with check (author = (select auth.uid()));
create policy "delete posts"      on public.posts for delete to authenticated using (author = (select auth.uid()) or (select private.is_mod()));
grant select, delete on public.posts to authenticated;
grant insert (board, body, item, price, picture, build) on public.posts to authenticated;
grant update (board, body) on public.posts to authenticated;

create policy "read comments"     on public.comments for select to authenticated using (not private.blocked(author) or (select private.is_mod()));
create policy "write comments"    on public.comments for insert to authenticated with check (author = (select auth.uid()) and (select private.may_write()) and exists (select 1 from public.posts p where p.id = post_id));
create policy "delete comments"   on public.comments for delete to authenticated using (author = (select auth.uid()) or (select private.is_mod()));
grant select, delete on public.comments to authenticated;
grant insert (post_id, body) on public.comments to authenticated;

create policy "see gratz"         on public.gratz for select to authenticated using (true);
create policy "give gratz"        on public.gratz for insert to authenticated with check (user_id = (select auth.uid()) and (select private.may_write()) and exists (select 1 from public.posts p where p.id = post_id));
create policy "take gratz back"   on public.gratz for delete to authenticated using (user_id = (select auth.uid()));
grant select, delete on public.gratz to authenticated;
grant insert (post_id) on public.gratz to authenticated;

create policy "your messages"     on public.messages for select to authenticated using ((select auth.uid()) in (sender, recipient));
create policy "write to a friend" on public.messages for insert to authenticated with check (sender = (select auth.uid()) and (select private.may_write()) and private.friend(recipient));
grant select on public.messages to authenticated;
grant insert (recipient, body) on public.messages to authenticated;

create policy "see guilds"        on public.guilds for select to authenticated using (true);
grant select on public.guilds to authenticated;
create policy "see members"       on public.guild_members for select to authenticated using (status = 'in' or user_id = (select auth.uid()) or (guild_id = (select private.my_guild()) and (select private.my_rank()) >= 2));
grant select on public.guild_members to authenticated;
create policy "read guild chat"   on public.guild_messages for select to authenticated using (guild_id = (select private.my_guild()));
create policy "write guild chat"  on public.guild_messages for insert to authenticated with check (author = (select auth.uid()) and guild_id = (select private.my_guild()) and (select private.may_write()));
create policy "delete guild chat" on public.guild_messages for delete to authenticated using (guild_id = (select private.my_guild()) and (author = (select auth.uid()) or (select private.my_rank()) >= 2));
grant select, delete on public.guild_messages to authenticated;
grant insert (guild_id, body) on public.guild_messages to authenticated;

create policy "your notifications"  on public.notifications for select to authenticated using (user_id = (select auth.uid()));
create policy "clear notifications" on public.notifications for delete to authenticated using (user_id = (select auth.uid()));
grant select, delete on public.notifications to authenticated;

create policy "mods read reports"  on public.reports for select to authenticated using ((select private.is_mod()));
create policy "mods close reports" on public.reports for delete to authenticated using ((select private.is_mod()));
grant select, delete on public.reports to authenticated;

-- ---------- who may call what ----------
revoke all on schema private from public, anon, authenticated;
revoke all on all functions in schema private from public, anon, authenticated;
grant usage on schema private to authenticated;
grant execute on function private.ok(), private.may_write(), private.is_mod(), private.blocked(uuid), private.friend(uuid), private.my_guild(), private.my_rank(), private.room_for_file() to authenticated;
do $$ declare f regprocedure;
begin
  for f in select p.oid::regprocedure from pg_proc p join pg_namespace n on n.oid = p.pronamespace where n.nspname = 'public'
    and p.proname in ('name_free', 'add_friend', 'accept_friend', 'block_person', 'read_messages', 'inbox', 'pulse', 'read_notes', 'guild_make', 'guild_edit', 'guild_join', 'guild_answer', 'guild_leave', 'guild_kick', 'guild_rank', 'guild_end', 'report', 'ban_person', 'pin_post', 'delete_my_account') loop
    execute format('revoke all on function %s from public, anon, authenticated', f);
    execute format('grant execute on function %s to authenticated', f);
  end loop;
end $$;
grant execute on function public.name_free(text) to anon;         -- the sign-up form checks a name before there is an account
grant usage on schema public to anon, authenticated;

-- ---------- pictures: up to 3 MB each, 300 per person, only into your own folder. Anyone who has a picture's link can open it. ----------
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types) values ('media', 'media', true, 3145728, array['image/webp'])
  on conflict (id) do update set public = excluded.public, file_size_limit = excluded.file_size_limit, allowed_mime_types = excluded.allowed_mime_types;
drop policy if exists "sintax see your files" on storage.objects;
drop policy if exists "sintax add your files" on storage.objects;
drop policy if exists "sintax remove your files" on storage.objects;
create policy "sintax see your files"    on storage.objects for select to authenticated using (bucket_id = 'media' and (storage.foldername(name))[1] = (select auth.uid())::text and (select private.ok()));
create policy "sintax add your files"    on storage.objects for insert to authenticated with check (bucket_id = 'media' and (storage.foldername(name))[1] = (select auth.uid())::text and (select private.may_write()) and (select private.room_for_file()));
create policy "sintax remove your files" on storage.objects for delete to authenticated using (bucket_id = 'media' and (storage.foldername(name))[1] = (select auth.uid())::text and (select private.ok()));

notify pgrst, 'reload schema';
commit;

-- should list 14 tables, each with "true"
select tablename as "table", rowsecurity as "locked" from pg_tables where schemaname = 'public' order by 1;
