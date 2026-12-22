# Copy-paste SQL — Supabase (Phase 2 proposal)

**Do not run on production without Dustin approving.** Same content as `sql/001_sync_os_phase2.sql`. Paste into Supabase SQL Editor only after review + backup.

```sql
-- CardFlow Sync OS Phase 2 - proposed Supabase schema
-- DO NOT RUN ON PRODUCTION without Dustin's approval.
-- Review first: confirm which existing database owns catalog vs account data,
-- confirm Row Level Security approach, and take a backup before applying.
--
-- Design notes:
-- * The Sync OS device NEVER connects to Supabase directly and never holds
--   Supabase keys. It talks HTTPS to the CardFlow server with its own
--   revocable device token; the server (service role) reads/writes these
--   tables. That is why there are no permissive RLS policies below:
--   RLS is enabled and anon/authenticated get no direct access by default.
-- * Only a SHA-256 hash of each device token is stored, never the token.
-- * Catalog IDs, physical inventory IDs and storage SKUs stay separate;
--   these tables only carry lookup requests/results.

create table if not exists public.sync_devices (
  id            text primary key,               -- e.g. 'dev-abc123...'
  owner_id      uuid,                            -- CardFlow account that owns the device
  name          text not null,
  token_hash    text not null,                   -- SHA-256 hex of device token
  scopes        text not null default 'heartbeat,poll,result',
  revoked       boolean not null default false,
  created_at    timestamptz not null default now(),
  last_heartbeat_at timestamptz
);

create table if not exists public.lookup_jobs (
  id            text primary key,               -- e.g. 'job-abc123...'
  owner_id      uuid,
  dedupe_key    text not null unique,            -- prevents duplicate jobs
  priority      integer not null default 2,      -- 1 high, 2 medium, 3 low
  status        text not null default 'pending'
                check (status in ('pending','running','done','failed')),
  payload       jsonb not null,                  -- game/name/set/number/finish/condition/requested
  claimed_by    text references public.sync_devices(id),
  attempts      integer not null default 0,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);
create index if not exists lookup_jobs_pending_idx
  on public.lookup_jobs (status, priority, created_at);

create table if not exists public.lookup_results (
  job_id        text primary key references public.lookup_jobs(id),
  device_id     text references public.sync_devices(id),
  result        jsonb not null,                  -- identity/price/image ref/source/confidence/collected_at
  created_at    timestamptz not null default now()
);

-- Row Level Security: on, with NO policies for anon/authenticated.
-- Only the CardFlow server (service role, which bypasses RLS) touches these.
-- If a future dashboard needs owner read access, add a narrow policy then, e.g.:
--   create policy "owner reads own devices" on public.sync_devices
--     for select to authenticated using (auth.uid() = owner_id);
alter table public.sync_devices   enable row level security;
alter table public.lookup_jobs    enable row level security;
alter table public.lookup_results enable row level security;

-- Rollback (only if applied and approved to undo):
-- drop table if exists public.lookup_results;
-- drop table if exists public.lookup_jobs;
-- drop table if exists public.sync_devices;
```
