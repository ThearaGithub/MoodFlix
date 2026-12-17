-- MoodFlix persistence schema.
-- Paste this whole file into the Supabase dashboard: SQL Editor -> New query.
-- It is safe to run more than once.

create table if not exists public.movie_actions (
    user_id    uuid    not null references auth.users (id) on delete cascade,
    movie_id   integer not null,
    action     text    not null check (action in ('like', 'pass', 'watchlist', 'seen')),
    created_at timestamptz not null default now(),
    primary key (user_id, movie_id, action)
);

-- Existing tables created before history was stored need the new action.
alter table public.movie_actions
    drop constraint if exists movie_actions_action_check;
alter table public.movie_actions
    add constraint movie_actions_action_check
    check (action in ('like', 'pass', 'watchlist', 'seen'));

create index if not exists movie_actions_user_id_idx
    on public.movie_actions (user_id);

alter table public.movie_actions enable row level security;

-- Each user can only read and change their own rows.
drop policy if exists "movie_actions read own" on public.movie_actions;
create policy "movie_actions read own"
    on public.movie_actions for select
    to authenticated
    using (auth.uid() = user_id);

drop policy if exists "movie_actions insert own" on public.movie_actions;
create policy "movie_actions insert own"
    on public.movie_actions for insert
    to authenticated
    with check (auth.uid() = user_id);

drop policy if exists "movie_actions update own" on public.movie_actions;
create policy "movie_actions update own"
    on public.movie_actions for update
    to authenticated
    using (auth.uid() = user_id)
    with check (auth.uid() = user_id);

drop policy if exists "movie_actions delete own" on public.movie_actions;
create policy "movie_actions delete own"
    on public.movie_actions for delete
    to authenticated
    using (auth.uid() = user_id);

grant select, insert, update, delete
    on public.movie_actions to authenticated;
