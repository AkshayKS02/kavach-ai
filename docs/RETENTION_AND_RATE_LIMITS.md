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

### Future Owner-Initiated Deletion Endpoints
1. `DELETE /api/scans/{scan_id}`
   - **Auth:** Mandatory valid, non-revoked `Authorization: Bearer <device_token>` (`_require_authenticated_device`).
   - **Authorization:** Match `where id = :scan_id and device_id = :auth.device_id` — return `404` for both missing and cross-device IDs. Never accept a caller-supplied `device_id`.
   - **Execution order:** Collect object keys from the matched row → delete DB row (or mark `deleted_at` soft-delete tombstone) → remove blobs from `scan-images` and `kannada-audio` → log sanitized deletion audit count (no PII, no signed URLs, no device token).
   - **Idempotency / Safety:** Never wipe another device's prefix; validate every object key starts with `{auth.device_id}/{scan_id}/`.
2. `DELETE /api/devices/me`
   - **Auth:** Mandatory valid Bearer token + explicit mobile confirmation dialog (matching `reconnectAsNewDevice` confirmation pattern).
   - **Execution order:** Revoke `public.devices.revoked_at` first (prevents concurrent new scans) → enumerate & delete all owned scans and `{auth.device_id}/*` blobs → retain only a minimal non-PII deletion audit record if legally needed.
