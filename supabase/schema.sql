-- Kavach Prototype Schema for Supabase Postgres
-- Covers: public.scans table, enum constraints, device history index, RLS policy notes,
-- and Storage bucket setup notes for `scan-images` and `kannada-audio`.

create extension if not exists pgcrypto;

create table if not exists public.scans (
    id uuid primary key default gen_random_uuid(),
    device_id text not null check (char_length(trim(device_id)) > 0),
    title text not null,
    doc_type text not null check (doc_type in ('shop_lease', 'supplier_quote')),
    business_profile text not null check (
        business_profile in (
            'udyam_micro',
            'udyam_small',
            'udyam_medium',
            'trader_unregistered'
        )
    ),
    created_at timestamptz not null default timezone('utc', now()),

    -- Media URLs / paths referencing Supabase Storage buckets below
    image_urls jsonb not null default '[]'::jsonb,
    audio_summary_url text,
    audio_summary_text_en text not null default '',
    audio_summary_text_kn text not null default '',

    -- Locked API Contract JSON payloads
    cost_breakdown jsonb not null,
    findings jsonb not null default '[]'::jsonb,

    -- Denormalized summary columns for fast GET /api/scans?device_id=<id>
    walk_away_count integer not null default 0 check (walk_away_count >= 0),
    missing_count integer not null default 0 check (missing_count >= 0),
    true_monthly_cost numeric(14, 2) not null default 0 check (true_monthly_cost >= 0),
    status_badge text not null default 'safe' check (status_badge in ('critical', 'warning', 'safe'))
);

create index if not exists idx_scans_device_created_at
    on public.scans (device_id, created_at desc);

-- Ensure backend service role retains table privileges explicitly (some projects
-- strip default grants on newly created tables in `public`).
grant select, insert, update, delete on table public.scans to service_role;

-- =============================================================================
-- Row Level Security (RLS)
-- =============================================================================
-- All prototype writes happen through the FastAPI backend using
-- SUPABASE_SERVICE_ROLE_KEY (which bypasses RLS). Enabling RLS ensures the anon
-- key cannot enumerate or tamper with other devices' contract scans.

alter table public.scans enable row level security;

-- Deny direct anon/authenticated client reads and mutations by default because
-- a plain `x-device-id` header is client-spoofable without verified JWT auth.
-- All prototype reads and writes go through the FastAPI backend using
-- SUPABASE_SERVICE_ROLE_KEY.
drop policy if exists "scans_select_own_device" on public.scans;
drop policy if exists "scans_deny_direct_select" on public.scans;
create policy "scans_deny_direct_select"
    on public.scans
    for select
    using (false);

-- If you later adopt Supabase Auth JWTs with a signed `sub`/`device_id` claim,
-- replace `scans_deny_direct_select` with a policy checking `auth.uid()` or the
-- signed JWT claim rather than an unsigned request header.

-- Explicitly deny direct anon/authenticated client mutations (backend writes via service role).
drop policy if exists "scans_deny_direct_insert" on public.scans;
create policy "scans_deny_direct_insert"
    on public.scans
    for insert
    with check (false);

drop policy if exists "scans_deny_direct_update" on public.scans;
create policy "scans_deny_direct_update"
    on public.scans
    for update
    using (false);

drop policy if exists "scans_deny_direct_delete" on public.scans;
create policy "scans_deny_direct_delete"
    on public.scans
    for delete
    using (false);

-- =============================================================================
-- Anonymous Device Bearer-Token Credentials (Closed Beta Phase 1A — DRAFT)
-- =============================================================================
-- Stores HMAC-SHA256 token hashes ONLY (never raw bearer tokens).
-- Uses text device_id to match existing public.scans.device_id without breaking
-- legacy/synthetic records. Hard FK from scans -> devices is intentionally
-- deferred until any pre-existing synthetic rows are archived or linked.

create table if not exists public.devices (
    device_id text primary key check (char_length(trim(device_id)) > 0),
    token_hash text not null unique,
    created_at timestamptz not null default timezone('utc', now()),
    last_seen_at timestamptz not null default timezone('utc', now()),
    rotated_at timestamptz,
    revoked_at timestamptz,
    -- Nullable future linkage for optional Supabase Auth migration
    user_id uuid null
);

revoke all on table public.devices from anon, authenticated;
grant select, insert, update, delete on table public.devices to service_role;

alter table public.devices enable row level security;

drop policy if exists "devices_deny_direct_all" on public.devices;
create policy "devices_deny_direct_all"
    on public.devices
    for all
    using (false)
    with check (false);

-- =============================================================================
-- Supabase Storage Bucket Setup Notes
-- =============================================================================
-- Create two PRIVATE buckets in Supabase Storage (Dashboard -> Storage) or via SQL:
--
--   1. `scan-images`
--      - Stores photographed/compressed contract pages (JPEG/PNG/WebP).
--      - Recommended limits: max 5 MB per file; MIME types image/jpeg, image/png, image/webp.
--      - Note: `backend/app/legibility.py` accepts raw uploads up to `MAX_IMAGE_BYTES = 25 MiB`
--        before mobile/server compression (e.g., max width 1600px JPEG 0.85) stores <= 5 MB here.
--      - Object key convention: `{device_id}/{scan_id}/page-{page_number}.jpg`
--      - Keep private because contracts contain PII, rent, and bank/PAN details;
--        issue short-lived signed URLs from the backend when returning ScanReport.
--
--   2. `kannada-audio`
--      - Stores Sarvam AI Bulbul V4 Flash Kannada summary & clause explanations.
--      - Recommended limits: max 10 MB per file; MIME types audio/wav, audio/mpeg, audio/mp3.
--      - Object key convention: `{device_id}/{scan_id}/summary-kn.wav` or `{finding_id}-kn.wav`
--      - Keep private and return signed URLs (or public only for non-sensitive demo assets).
--
-- Example SQL to provision buckets (run once with service/owner role in Supabase SQL editor):
/*
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values
    ('scan-images', 'scan-images', false, 5242880, array['image/jpeg', 'image/png', 'image/webp']),
    ('kannada-audio', 'kannada-audio', false, 10485760, array['audio/wav', 'audio/mpeg', 'audio/mp3'])
on conflict (id) do nothing;
*/
