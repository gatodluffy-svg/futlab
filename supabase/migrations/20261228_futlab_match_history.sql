-- FutLab permanent match-history store.
-- Apply once in Supabase SQL Editor (or with Supabase CLI migrations).
create table if not exists public.futlab_match_history (
  match_id text primary key,
  league_code text not null,
  kickoff timestamptz not null,
  home_team text not null,
  away_team text not null,
  status text not null,
  home_score integer not null,
  away_score integer not null,
  result jsonb not null default '{}'::jsonb,
  statistics jsonb not null default '[]'::jsonb,
  events jsonb not null default '[]'::jsonb,
  lineups jsonb not null default '[]'::jsonb,
  player_ratings jsonb not null default '[]'::jsonb,
  closing_odds jsonb,
  analysis_notes jsonb not null default '{}'::jsonb,
  closed_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists futlab_match_history_kickoff_idx
  on public.futlab_match_history (kickoff desc);

create index if not exists futlab_match_history_league_kickoff_idx
  on public.futlab_match_history (league_code, kickoff desc);

alter table public.futlab_match_history enable row level security;

-- No public/anon writes: the history is permanent analytical data and must not
-- be forgeable by visitors using the publishable/anon key.
revoke all on table public.futlab_match_history from anon, authenticated;
grant all on table public.futlab_match_history to service_role;
