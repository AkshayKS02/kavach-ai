# Kavach — Rate Limiting, Spend Protection & Retention Design

## 1. Shared Rate Limiting Architecture (Phase 1G H-1)

Kavach enforces atomic, fixed-window rate limits without requiring Redis or an extra paid service:

| Backend | Activation | Multi-Worker Safe? | Failure Behavior |
|---|---|---|---|
| `SqliteRateLimiter` | Local fallback (`SUPABASE_*` blank) | Single host (threads + multiple processes via `WAL` + `BEGIN IMMEDIATE`) | Fails closed with HTTP `503` + `Retry-After: 30` |
| `SupabaseRateLimiter` | Live Supabase (`SUPABASE_*` set) | **Yes** (unlimited API workers via `SECURITY INVOKER` Postgres RPCs `public.consume_rate_limit` & `public.consume_rate_limit_batch`, using PostgreSQL `now()` as the sole clock) | Fails closed with HTTP `503` + `Retry-After: 30` |

### Atomic Multi-Quota Scan Enforcement (Phase 1G.4)

`POST /api/scan` evaluates all applicable quotas (`scan_global_day` if configured → `scan_dev_day` → `scan_dev_min`) in a **single atomic database operation** (`consume_rate_limit_batch` on Postgres; `BEGIN IMMEDIATE` on SQLite):
- Zero Python-clock `peek()` enforcement remains.
- Deadlock-free canonical `(bucket_key, window_start)` `FOR UPDATE` row locking ensures concurrent requests across multiple devices cannot exceed the global daily cap.
- If **any** quota is exhausted, **zero** other quotas are incremented.

Bucket keys are stored as `rl:<scope>:<sha256[:32]>` so raw client IPs and device IDs are not written verbatim into `rate_limit_buckets`. Fixed-window counters can permit up to `2×` the limit right across a window boundary; changing numeric limits does **not** reset existing counters (bucket keys exclude limits).

### Default Quotas (configurable via `backend/.env`)

| Variable | Default | Scope / Identity |
|---|---:|---|
| `RATE_LIMIT_ENABLED` | `true` | Master toggle (recommended `true` in all beta/prod environments) |
| `RATE_LIMIT_REGISTER_PER_IP_PER_HOUR` | `20` | `POST /api/devices/register`, keyed by client IP (pre-auth) |
| `RATE_LIMIT_ROTATE_PER_DEVICE_PER_HOUR` | `10` | `POST /api/devices/rotate`, keyed by authenticated `device_id` |
| `RATE_LIMIT_LEGIBILITY_PER_DEVICE_PER_MIN` | `30` | `POST /api/legibility`, keyed by authenticated `device_id` (falls back to IP only when anonymous legacy mode is active) |
| `RATE_LIMIT_SCAN_PER_DEVICE_PER_MIN` | `6` | `POST /api/scan`, keyed by verified `device_id` (runs **before** Gemini/Sarvam) |
| `RATE_LIMIT_SCAN_PER_DEVICE_PER_DAY` | `20` | `POST /api/scan`, daily cap per verified `device_id` |
| `RATE_LIMIT_SCAN_GLOBAL_PER_DAY` | *(unset)* | **Global daily paid-scan circuit breaker** across ALL devices & workers (**owner decision required before external beta**) |
| `RATE_LIMIT_TRUST_PROXY_HEADERS` | `false` | Set `true` **only** behind a trusted reverse proxy that appends client IP to `X-Forwarded-For` |
| `RATE_LIMIT_TRUSTED_PROXY_HOPS` | `1` | Number of trusted proxy hops counted **right-to-left** when reading `X-Forwarded-For` (blocks attacker-prepended spoofing) |

### Cleanup Strategy

- **Postgres (`public.consume_rate_limit`):** low-frequency probabilistic cleanup (`random() < 0.02`) deleting at most `50` expired rows locked by primary key with `FOR UPDATE SKIP LOCKED` (zero deadlock/contention risk, zero `pg_cron` dependency).
- **SQLite (`SqliteRateLimiter`):** bounded cleanup at most once every `5` minutes (max `200` rows per run).

### Required Live Rollout Step

Before restarting the live Supabase-backed backend with Phase 1G.4 code:
1. Review and apply the **DRAFT** `public.rate_limit_buckets`, 3-argument `public.consume_rate_limit(text, integer, integer)`, and `public.consume_rate_limit_batch(jsonb)` SQL section in `supabase/schema.sql` (it drops the obsolete 4-argument overload if present).
2. Confirm `service_role` can execute both `public.consume_rate_limit(text, integer, integer)` and `public.consume_rate_limit_batch(jsonb)` while `PUBLIC`, `anon`, and `authenticated` cannot.
3. Set `RATE_LIMIT_SCAN_GLOBAL_PER_DAY` to your chosen daily paid-scan budget before inviting external beta testers (invalid non-empty values fail fast at startup with `ValueError`).
4. Because the limiter **fails closed**, starting the live backend before applying that SQL will return HTTP `503` on rate-limited endpoints (`register`, `rotate`, `legibility`, `scan`).

---

## 2. Data Retention & Future Deletion Design

*(Design only — no automatic or destructive deletion is implemented in Phase 1G.)*

### Retention Policy Proposal (for closed beta → launch)
- **Contract images (`scan-images`):** retain up to `90` days (or until user requests deletion). Commercial leases and quotes contain PII, signatures, and banking details.
- **Kannada audio (`kannada-audio`):** retain alongside the parent scan row (`90` days); delete whenever the parent scan is deleted.
- **Scan metadata (`public.scans`):** retain while parent media exists; purge orphaned metadata if a hard-delete completes.
- **Rate-limit buckets (`public.rate_limit_buckets`):** auto-pruned opportunistically once `expires_at < now`.
- **Legacy pre-Phase-1B synthetic rows:** retain untouched until explicitly archived by owner decision.

### Implemented Owner-Authorized Deletion Endpoints (Phase 1I.1)

1. `DELETE /api/scans/{scan_id}`
   - **Auth:** Mandatory valid, non-revoked `Authorization: Bearer <device_token>` (`_require_authenticated_device`; legacy `device_id` is never accepted).
   - **Ownership:** Looks up `where id = :scan_id and device_id = :auth.device_id`. Returns HTTP `404` for missing IDs, invalid UUIDs, cross-device IDs, and repeated deletion attempts.
   - **Key validation:** Every object key in `image_urls`, `audio_summary_url`, and `findings[].audio_url` must strictly match `{auth.device_id}/{scan_id}/{filename}`. Invalid/unowned keys are skipped and counted.
   - **Partial failure handling:** Deletes owned private blobs from `scan-images` and `kannada-audio` first (missing blobs are treated as idempotently deleted). If any storage delete fails, the database row is **retained** and HTTP `502` is returned so retrying `DELETE /api/scans/{scan_id}` completes cleanup without untracked orphaned blobs.
   - **Success:** Deletes the DB row with `where id = :scan_id and device_id = :auth.device_id` and returns `{"deleted": true, "scan_id": "...", "deleted_blobs": N}`.

2. `DELETE /api/devices/me` (`?purge_data=true|false`, default `true`)
   - **Auth:** Mandatory valid, non-revoked Bearer token.
   - **Execution order:** Sets `public.devices.revoked_at` **first** so concurrent requests using the revoked token immediately receive HTTP `401`. When `purge_data=true`, enumerates only `auth.device_id`'s scans and deletes each via `delete_scan(...)` (never touches other devices' rows or blobs).
   - **Response:** Returns HTTP `200` (`status="revoked"`) when all owned scans are removed, or HTTP `202` (`status="revoked_partial_cleanup"`) if `failed_scans > 0` so operator retention tooling can finish cleanup.
   - **Mobile recovery consequences:** Once revoked, the device's stored bearer token can **never** be reused (every protected request returns HTTP `401` and surfaces `AuthErrorCard`). The user must confirm **"Reconnect as New Device"** to clear local credentials and register a fresh anonymous identity; previous anonymous history does not transfer (and was purged if `purge_data=true`).

### Operator Retention Purge CLI (Dry-Run First, Not Auto-Scheduled)

No automatic background scheduler runs against production during closed beta. Operators run `backend/scripts/purge_expired_scans.py` manually:

```bash
# 1. Dry-run preview (default; zero deletions, non-PII JSON summary)
python backend/scripts/purge_expired_scans.py --dry-run --days 90

# 2. Local SQLite execution (requires explicit flag AND exact confirmation token)
python backend/scripts/purge_expired_scans.py --execute --confirm PURGE-EXPIRED-SCANS --days 90

# 3. Live Supabase execution (additionally requires --allow-supabase)
python backend/scripts/purge_expired_scans.py --execute --confirm PURGE-EXPIRED-SCANS --allow-supabase --days 90
```

Audit output includes only aggregate counts (`backend`, `candidates_found`, `would_delete_blobs`, `deleted_scans`, `deleted_blobs`, `failed_scans`, `skipped_invalid_keys`, `skipped_invalid_timestamps`) and UTC ISO timestamps (`cutoff_utc`, `oldest_candidate_utc`, `newest_candidate_utc`).

**Recovery for `202 revoked_partial_cleanup`:** When `DELETE /api/devices/me` revokes a device but 1 or more owned scans fail cleanup (`failed_scans > 0`), the revoked token cannot retry. Operators identify residual scans for revoked devices via service-role query (`select s.id from public.scans s join public.devices d on d.device_id = s.device_id where d.revoked_at is not null`), verify owned storage keys strictly match `{device_id}/{scan_id}/`, and rerun `store.delete_scan(scan_id, device_id)` (or let the 90-day retention CLI purge them once expired).

### Global Daily Spend Cap Guidance (`RATE_LIMIT_SCAN_GLOBAL_PER_DAY`)

`RATE_LIMIT_SCAN_GLOBAL_PER_DAY` is enforced atomically across all devices and backend workers inside `public.consume_rate_limit_batch` (using PostgreSQL `now()`). When unset (`None`), **no cross-device daily spend cap is active**.

| Supervised Beta Size | Recommended Cap | Max Daily Gemini Calls (`retry_options=None`) | Max Daily Sarvam Calls (`SARVAM_TTS_PER_FINDING=false`) |
|---|---:|---:|---:|
| Tiny alpha (5–10 testers) | `50` | `50` | `50` |
| Small closed beta (10–25 testers) | `100` | `100` | `100` |
| Larger closed beta (25–50 testers) | `250` | `250` | `250` |

**Operational caveats:**
- Fixed UTC-day windows (`00:00Z`–`23:59Z`) can permit up to `2×` the cap across a midnight boundary burst.
- Upstream Gemini `5xx` errors currently still consume `1` scan quota slot (because the atomic batch runs before extraction to prevent race-condition over-spend).
- Never enable `RATE_LIMIT_TRUST_PROXY_HEADERS=true` unless deployed behind a reverse proxy that appends the client IP on the right, and verify `RATE_LIMIT_TRUSTED_PROXY_HOPS`.

### HTTPS Deployment Requirements (Before External Users)

- Terminate TLS at a reverse proxy / managed platform (`https://api.<domain>`) and set `EXPO_PUBLIC_API_URL` to HTTPS in production mobile builds.
- Restrict `ALLOWED_ORIGINS` strictly to production web origins (if any).
- Set `AUTH_REQUIRE_DEVICE_TOKEN=true`, `ALLOW_LEGACY_DEVICE_ID=false`, strong `DEVICE_TOKEN_PEPPER` (≥32 bytes), explicit `LOCAL_MEDIA_SIGNING_SECRET` if using local fallback, and explicit `RATE_LIMIT_SCAN_GLOBAL_PER_DAY`.
- Verify `LOG_LEVEL=INFO` emits structured `app.*` token usage and sanitized Gemini error codes to the host log collector.
