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
-- Shared Atomic Rate Limiting (Closed Beta Phase 1G.2 — DRAFT, NOT YET APPLIED)
-- =============================================================================
-- Stores SHA-256 hashed bucket keys only (never raw client IPs or device IDs).
-- Uses SECURITY INVOKER (service_role holds explicit privileges), empty search_path,
-- strict parameter validation, PostgreSQL's authoritative clock, and low-frequency
-- SKIP LOCKED cleanup. Apply BEFORE running the updated backend with
-- RATE_LIMIT_ENABLED=true against Supabase (backend fails closed with HTTP 503
-- if this RPC is missing).

create table if not exists public.rate_limit_buckets (
    bucket_key text not null check (
        pg_catalog.char_length(bucket_key) between 1 and 128
        and bucket_key ~ '^rl:[a-z0-9_]+:[0-9a-f]{32}$'
    ),
    window_start bigint not null check (window_start >= 0),
    count integer not null default 0 check (count >= 0),
    expires_at bigint not null,
    primary key (bucket_key, window_start),
    check (expires_at > window_start)
);

create index if not exists idx_rate_limit_buckets_expires_at
    on public.rate_limit_buckets (expires_at);

revoke all on table public.rate_limit_buckets from public, anon, authenticated;
grant select, insert, update, delete on table public.rate_limit_buckets to service_role;

alter table public.rate_limit_buckets enable row level security;

drop policy if exists "rate_limit_deny_direct_all" on public.rate_limit_buckets;
create policy "rate_limit_deny_direct_all"
    on public.rate_limit_buckets
    for all
    using (false)
    with check (false);

-- Drop obsolete 4-argument overload (caller-supplied p_now_epoch) if present.
drop function if exists public.consume_rate_limit(text, integer, integer, bigint);

create or replace function public.consume_rate_limit(
    p_bucket_key text,
    p_window_seconds integer,
    p_limit integer
)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
    v_now bigint;
    v_window bigint;
    v_window_start bigint;
    v_expires_at bigint;
    v_retry_after bigint;
    v_count integer;
begin
    if p_bucket_key is null
        or pg_catalog.char_length(p_bucket_key) < 1
        or pg_catalog.char_length(p_bucket_key) > 128
        or p_bucket_key !~ '^rl:[a-z0-9_]+:[0-9a-f]{32}$' then
        raise exception 'Invalid rate-limit bucket key' using errcode = '22023';
    end if;

    if p_window_seconds is null or p_window_seconds < 1 or p_window_seconds > 604800 then
        raise exception 'Invalid rate-limit window_seconds (expected 1..604800)' using errcode = '22023';
    end if;

    if p_limit is null or p_limit < 1 or p_limit > 100000 then
        raise exception 'Invalid rate-limit limit (expected 1..100000)' using errcode = '22023';
    end if;

    v_now := pg_catalog.floor(extract(epoch from pg_catalog.now()))::bigint;
    v_window := p_window_seconds::bigint;
    v_window_start := (v_now / v_window) * v_window;
    v_expires_at := v_window_start + v_window;
    v_retry_after := least(v_window, greatest(1::bigint, v_expires_at - v_now));

    insert into public.rate_limit_buckets (bucket_key, window_start, count, expires_at)
    values (p_bucket_key, v_window_start, 1, v_expires_at)
    on conflict (bucket_key, window_start)
    do update set count = public.rate_limit_buckets.count + 1
    returning count into v_count;

    -- Probabilistic bounded cleanup using primary-key lock + SKIP LOCKED to avoid contention.
    if pg_catalog.random() < 0.02 then
        delete from public.rate_limit_buckets b
        using (
            select bucket_key, window_start
            from public.rate_limit_buckets
            where expires_at < v_now
            limit 50
            for update skip locked
        ) expired
        where b.bucket_key = expired.bucket_key
          and b.window_start = expired.window_start;
    end if;

    return pg_catalog.jsonb_build_object(
        'allowed', v_count <= p_limit,
        'current_count', v_count,
        'retry_after_seconds', v_retry_after::integer
    );
end;
$$;

revoke all on function public.consume_rate_limit(text, integer, integer) from public, anon, authenticated;
grant execute on function public.consume_rate_limit(text, integer, integer) to service_role;

-- Atomic multi-quota RPC (Phase 1G.4 — DRAFT, NOT YET APPLIED).
-- Evaluates 1..5 quotas against a SINGLE PostgreSQL now() instant using
-- deadlock-free canonical (bucket_key, window_start) FOR UPDATE locking.
-- If ANY quota is exhausted, returns allowed=false WITHOUT incrementing ANY row.
create or replace function public.consume_rate_limit_batch(
    p_checks jsonb
)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
    v_now bigint;
    v_len integer;
    v_idx integer;
    v_item jsonb;
    v_label text;
    v_bucket_key text;
    v_window_seconds integer;
    v_window bigint;
    v_limit integer;
    v_window_start bigint;
    v_expires_at bigint;
    v_retry_after bigint;
    v_count integer;
    v_lock_rec record;
    v_denied_label text := null;
    v_denied_retry bigint := 0;
    v_denied_count integer := 0;
    v_parsed jsonb := '[]'::jsonb;
begin
    if p_checks is null or pg_catalog.jsonb_typeof(p_checks) <> 'array' then
        raise exception 'Invalid rate-limit checks payload (expected JSON array)' using errcode = '22023';
    end if;

    v_len := pg_catalog.jsonb_array_length(p_checks);
    if v_len < 1 or v_len > 5 then
        raise exception 'Invalid rate-limit checks length (expected 1..5)' using errcode = '22023';
    end if;

    v_now := pg_catalog.floor(extract(epoch from pg_catalog.now()))::bigint;

    -- 1. Validate every check and resolve window bounds against ONE authoritative clock.
    for v_idx in 0..(v_len - 1) loop
        v_item := p_checks -> v_idx;
        if v_item is null or pg_catalog.jsonb_typeof(v_item) <> 'object' then
            raise exception 'Invalid rate-limit check entry' using errcode = '22023';
        end if;

        v_label := v_item ->> 'label';
        v_bucket_key := v_item ->> 'bucket_key';

        if v_label is null or v_label !~ '^[a-z0-9_]{1,64}$' then
            raise exception 'Invalid rate-limit check label' using errcode = '22023';
        end if;

        if v_bucket_key is null
            or pg_catalog.char_length(v_bucket_key) < 1
            or pg_catalog.char_length(v_bucket_key) > 128
            or v_bucket_key !~ '^rl:[a-z0-9_]+:[0-9a-f]{32}$' then
            raise exception 'Invalid rate-limit bucket key' using errcode = '22023';
        end if;

        if pg_catalog.jsonb_typeof(v_item -> 'window_seconds') <> 'number'
            or pg_catalog.jsonb_typeof(v_item -> 'limit') <> 'number' then
            raise exception 'Invalid rate-limit numeric parameters' using errcode = '22023';
        end if;

        if (v_item ->> 'window_seconds') !~ '^[0-9]+$'
            or (v_item ->> 'limit') !~ '^[0-9]+$' then
            raise exception 'Rate-limit numeric parameters must be positive integers' using errcode = '22023';
        end if;

        v_window_seconds := (v_item ->> 'window_seconds')::integer;
        v_limit := (v_item ->> 'limit')::integer;

        if v_window_seconds < 1 or v_window_seconds > 604800 then
            raise exception 'Invalid rate-limit window_seconds (expected 1..604800)' using errcode = '22023';
        end if;

        if v_limit < 1 or v_limit > 100000 then
            raise exception 'Invalid rate-limit limit (expected 1..100000)' using errcode = '22023';
        end if;

        v_window := v_window_seconds::bigint;
        v_window_start := (v_now / v_window) * v_window;
        v_expires_at := v_window_start + v_window;
        v_retry_after := least(v_window, greatest(1::bigint, v_expires_at - v_now));

        v_parsed := v_parsed || pg_catalog.jsonb_build_array(
            pg_catalog.jsonb_build_object(
                'ord', v_idx,
                'label', v_label,
                'bucket_key', v_bucket_key,
                'window_start', v_window_start,
                'expires_at', v_expires_at,
                'limit', v_limit,
                'retry_after_seconds', v_retry_after
            )
        );
    end loop;

    -- 2. Ensure rows exist & lock in canonical (bucket_key, window_start) order to prevent deadlocks.
    for v_lock_rec in
        select distinct
            elem ->> 'bucket_key' as bucket_key,
            (elem ->> 'window_start')::bigint as window_start,
            (elem ->> 'expires_at')::bigint as expires_at
        from pg_catalog.jsonb_array_elements(v_parsed) as elem
        order by 1 asc, 2 asc
    loop
        insert into public.rate_limit_buckets (bucket_key, window_start, count, expires_at)
        values (v_lock_rec.bucket_key, v_lock_rec.window_start, 0, v_lock_rec.expires_at)
        on conflict (bucket_key, window_start) do nothing;

        perform 1
        from public.rate_limit_buckets
        where bucket_key = v_lock_rec.bucket_key
          and window_start = v_lock_rec.window_start
        for update;
    end loop;

    -- 3. Reject immediately (in caller priority order) WITHOUT incrementing any row if any quota is full.
    for v_lock_rec in
        select
            (elem ->> 'ord')::integer as ord,
            elem ->> 'label' as label,
            elem ->> 'bucket_key' as bucket_key,
            (elem ->> 'window_start')::bigint as window_start,
            (elem ->> 'limit')::integer as lim,
            (elem ->> 'retry_after_seconds')::bigint as retry_after_seconds
        from pg_catalog.jsonb_array_elements(v_parsed) as elem
        order by (elem ->> 'ord')::integer asc
    loop
        select b.count into v_count
        from public.rate_limit_buckets b
        where b.bucket_key = v_lock_rec.bucket_key
          and b.window_start = v_lock_rec.window_start;

        if v_count >= v_lock_rec.lim then
            v_denied_label := v_lock_rec.label;
            v_denied_retry := v_lock_rec.retry_after_seconds;
            v_denied_count := v_count;
            exit;
        end if;
    end loop;

    if v_denied_label is not null then
        return pg_catalog.jsonb_build_object(
            'allowed', false,
            'denied_label', v_denied_label,
            'current_count', v_denied_count,
            'retry_after_seconds', v_denied_retry::integer
        );
    end if;

    -- 4. All quotas passed — atomically increment every distinct bucket once.
    for v_lock_rec in
        select distinct
            elem ->> 'bucket_key' as bucket_key,
            (elem ->> 'window_start')::bigint as window_start
        from pg_catalog.jsonb_array_elements(v_parsed) as elem
        order by 1 asc, 2 asc
    loop
        update public.rate_limit_buckets
        set count = count + 1
        where bucket_key = v_lock_rec.bucket_key
          and window_start = v_lock_rec.window_start;
    end loop;

    -- Probabilistic bounded cleanup using primary-key lock + SKIP LOCKED.
    if pg_catalog.random() < 0.02 then
        delete from public.rate_limit_buckets b
        using (
            select bucket_key, window_start
            from public.rate_limit_buckets
            where expires_at < v_now
            limit 50
            for update skip locked
        ) expired
        where b.bucket_key = expired.bucket_key
          and b.window_start = expired.window_start;
    end if;

    return pg_catalog.jsonb_build_object(
        'allowed', true,
        'denied_label', null,
        'current_count', null,
        'retry_after_seconds', 0
    );
end;
$$;

revoke all on function public.consume_rate_limit_batch(jsonb) from public, anon, authenticated;
grant execute on function public.consume_rate_limit_batch(jsonb) to service_role;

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
