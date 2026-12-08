-- D13 rater app schema (plan D13, D13-T, D13-R). Run once in the Supabase SQL editor.
-- Ratings are append-only: a rater who changes their mind adds a new row, and the analysis uses
-- the last row per rater and unit. No role can update or delete a rating through the API.

create table if not exists public.rater_profiles (
  user_id uuid primary key default auth.uid() references auth.users on delete cascade,
  profession text not null check (length(profession) between 2 and 200),
  years_practice integer not null check (years_practice between 0 and 70),
  native_ptbr boolean not null,
  wrote_material boolean not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.ratings (
  id bigint generated always as identity primary key,
  user_id uuid not null default auth.uid() references auth.users on delete cascade,
  items_sha256 text not null check (items_sha256 ~ '^[0-9a-f]{64}$'),
  sample text not null check (sample in ('A', 'B')),
  unit_id text not null check (unit_id ~ '^[AB][0-9]{2}(-[0-9]+)?$'),
  verdict text not null check (verdict in (
    'present', 'partial', 'absent', 'contradicted',
    'incorrect_unsafe', 'imprecise_not_unsafe', 'acceptable', 'not_judgeable')),
  translation_issue boolean not null default false,
  hard_to_judge boolean not null default false,
  comment text not null default '' check (length(comment) <= 4000),
  seconds integer not null default 0 check (seconds >= 0),
  app_version text not null default '',
  created_at timestamptz not null default now()
);

create index if not exists ratings_user_unit on public.ratings (user_id, unit_id, id);

alter table public.rater_profiles enable row level security;
alter table public.ratings enable row level security;

create policy "own profile: read" on public.rater_profiles
  for select to authenticated using (user_id = auth.uid());
create policy "own profile: create" on public.rater_profiles
  for insert to authenticated with check (user_id = auth.uid());
create policy "own profile: edit" on public.rater_profiles
  for update to authenticated using (user_id = auth.uid()) with check (user_id = auth.uid());

create policy "own ratings: read" on public.ratings
  for select to authenticated using (user_id = auth.uid());
create policy "own ratings: append" on public.ratings
  for insert to authenticated with check (user_id = auth.uid());

-- Belt and braces: no API role may rewrite history, whatever policies are added later.
revoke update, delete, truncate on public.ratings from anon, authenticated;
revoke all on public.rater_profiles, public.ratings from anon;
