# Kavach Backend — Docker & Render Deployment Runbook

> **Status:** Deployment artifacts only. Nothing has been deployed yet.  
> **Target:** Managed HTTPS container hosting on Render (`singapore` region, closest to Karnataka).

---

## 1. Local Docker Build & Safe Smoke Test

Run from repository root (requires Docker Desktop):

```bash
# Build image (context is backend/; .dockerignore excludes .env, tests, venv, DBs)
docker build -t kavach-backend:local backend/

# Verify no .env or secret files entered the image
docker run --rm --entrypoint sh kavach-backend:local -c "find /app -maxdepth 3 -name '.env*' -o -name '*.db' -o -name '*.key'"

# Run offline smoke test (MOCK_AI=true, temporary /tmp storage, strict auth enabled).
# LOCAL_DB_PATH / LOCAL_STORAGE_DIR are required because /app is owned by root:root
# and unprivileged user `kavach` (UID 10001) cannot create /app/.local.
docker run --rm -p 8000:8000 \
  -e MOCK_AI=true \
  -e LOCAL_DB_PATH=/tmp/kavach/kavach.db \
  -e LOCAL_STORAGE_DIR=/tmp/kavach/storage \
  -e DEVICE_TOKEN_PEPPER=test-only-local-pepper-at-least-32-bytes-long \
  -e AUTH_REQUIRE_DEVICE_TOKEN=true \
  -e ALLOW_LEGACY_DEVICE_ID=false \
  -e RATE_LIMIT_ENABLED=true \
  -e LOG_LEVEL=INFO \
  kavach-backend:local
```

Verify in another shell:
```bash
curl -i http://127.0.0.1:8000/health      # Expect 200 {"status":"ok","mock_ai":true,"storage_backend":"local"}
curl -i http://127.0.0.1:8000/api/scans   # Expect 401 Unauthorized (strict auth enforced)
```

---

## 2. Required Production Environment Variables

Configure all secrets exclusively in **Render Dashboard → Environment** (never commit them):

| Variable | Secret? | Supervised Beta Value | Notes |
|---|---|---|---|
| `MOCK_AI` | No | `false` | Enables live Gemini + Sarvam |
| `GEMINI_API_KEY` | **Yes** | *(Google AI Studio key)* | Server-side only |
| `GEMINI_MODEL` | No | `gemini-3.5-flash-lite` | Verified GA model |
| `GEMINI_TIMEOUT_MS` | No | `60000` | Keep at `60000` until real staging/prod latency evidence warrants lowering |
| `SARVAM_API_KEY` | **Yes** | *(Sarvam key)* | Server-side only |
| `SARVAM_TTS_MODEL` | No | `bulbul:v4-flash` | Verified Kannada TTS |
| `SARVAM_TTS_SPEAKER` | No | `chaitra_kn_conversation` | Verified female Kannada voice |
| `SARVAM_TTS_PER_FINDING` | No | `false` | Keeps TTS at 1 call per scan |
| `SUPABASE_URL` | **Yes** | *(Project URL)* | Postgres + private Storage |
| `SUPABASE_SERVICE_ROLE_KEY` | **Yes** | *(Service role key)* | Never put in `mobile/.env` |
| `STORAGE_SIGNED_URL_TTL_SECONDS` | No | `1800` | 30-min signed media URLs (align from local `3600`) |
| `DEVICE_TOKEN_PEPPER` | **Yes** | *(≥32 random bytes)* | Generate via `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `AUTH_REQUIRE_DEVICE_TOKEN` | No | `true` | Mandatory Bearer auth |
| `ALLOW_LEGACY_DEVICE_ID` | No | `false` | Blocks spoofed `?device_id=` |
| `RATE_LIMIT_ENABLED` | No | `true` | Fails closed with HTTP `503` if RPC unavailable |
| `RATE_LIMIT_SCAN_GLOBAL_PER_DAY` | No | **`100`** | Caps 10–25 user beta spend (`50` for week-1 alpha) |
| `RATE_LIMIT_TRUST_PROXY_HEADERS` | No | `false` *(until verified)* | See Section 4 before enabling |
| `RATE_LIMIT_TRUSTED_PROXY_HOPS` | No | `1` *(verify)* | Right-to-left hop count |
| `ALLOWED_ORIGINS` | No | `""` | Empty for native-mobile-only beta |
| `LOG_LEVEL` | No | `INFO` | Emits token-usage & redacted Gemini status codes |

> **Important:** Apply and verify `public.devices`, `public.rate_limit_buckets`, `consume_rate_limit`, and `consume_rate_limit_batch` in Supabase before starting the service (already applied on the current live project).

---

## 3. Render Free-Tier Deployment Steps (Manual — When Authorized)

> **Free-Tier Scope & Limitations (`plan: free`):**
> - **Confirm `Free` on preview:** Verify the Blueprint preview shows `Free` (`$0/mo` compute on a Hobby workspace) before applying so no paid instance is provisioned.
> - **Spin-down & cold starts:** Free web services spin down after **15 minutes** without inbound traffic and take **~1 minute** to wake. A cold start can exceed mobile `15s` auth/list/report timeouts (requiring a retry once awake) and reduce headroom on `90s` scan / `~100s` proxy timeouts.
> - **Compute & monthly hours:** `~0.1 CPU` and **512 MB RAM** (watch memory during concurrent OpenCV/Pillow uploads). Workspaces include **750 free instance hours/month**; exhausting the allowance suspends free services until the next month.
> - **Ephemeral filesystem:** Local container files are wiped on restart, redeploy, or spin-down. **Supabase Postgres and private Storage buckets** remain the sole persistent store for devices, scans, rate-limit buckets, images, and audio.
> - **No Shell / SSH:** Render's Dashboard Shell tab and SSH access are **unavailable** on Free web services; run maintenance scripts from an authorized operator machine (Section 7).
> - **Supervised beta caveat:** Suitable for zero-cost evaluation and small supervised demos where waking delays are acceptable; **not** suitable for reliable unattended production.

1. Push desired commit to `main` on GitHub (do **not** rely on `autoDeploy`).
2. In Render Dashboard: **New → Blueprint** (select `render.yaml` and confirm `rootDir`, `dockerfilePath`, `dockerContext`, and `plan: free` in the preview) *or* **New → Web Service → Connect `kavach-ai`**, setting:
   - Runtime: `Docker`
   - Root Directory: `backend`
   - Dockerfile Path: `./Dockerfile`
   - Health Check Path: `/health`
   - Region: `Singapore`
   - Plan: `Free` (`$0/mo` compute; see limitations above)
   - Note: `render.yaml` keeps `autoDeploy: false` (Render's legacy alias for `autoDeployTrigger: 'off'`).
3. Enter all `sync: false` secrets in Render's Environment tab.
4. Trigger a manual deploy.
5. Watch startup logs for: `Application startup complete.` and `Uvicorn running on http://0.0.0.0:10000`.

---

## 4. Proxy Headers, Timeouts & Payload Considerations

- **PORT handling:** Render injects `PORT` (typically `10000`). The Dockerfile CMD runs `exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --timeout-graceful-shutdown 15`, so Uvicorn binds dynamically and receives `SIGTERM` directly as PID 1.
- **`X-Forwarded-For` & registration rate-limit caveat:** Render places Cloudflare and Render's load balancer in front of containers and appends proxy entries. Because `_get_client_ip()` in `backend/app/main.py` indexes `X-Forwarded-For` **right-to-left**, setting `RATE_LIMIT_TRUST_PROXY_HEADERS=true` with `HOPS=1` would read a proxy IP rather than the caller's real IP. Keep `RATE_LIMIT_TRUST_PROXY_HEADERS=false` initially. **Operational impact:** while `RATE_LIMIT_TRUST_PROXY_HEADERS=false`, client-IP rate limiting on `POST /api/devices/register` (`RATE_LIMIT_REGISTER_PER_IP_PER_HOUR=20`) may use the container peer IP (Render load balancer IP), so multiple users onboarding in the same hour can share that single bucket until proxy trust is calibrated on staging (never log raw client IPs permanently).
- **Request timeout (narrow `10s` margin):** Render's origin allows long responses (up to 100 minutes), but Cloudflare's proxy layer enforces roughly a **`100s`** HTTP read timeout (`524`). The mobile scan timeout (`DEFAULT_SCAN_TIMEOUT_MS` in `mobile/services/api.ts`) is **`90s`**, leaving a **narrow `10s` margin** below `100s`. Worst-case scan (`60s` `GEMINI_TIMEOUT_MS` + `15s` Sarvam `httpx` timeout + uploads) is `~85s` — only `~5s` before mobile aborts and `~15s` before edge `524`. Do not change `GEMINI_TIMEOUT_MS` blindly; adjust only after observing real staging/production latency or timeout evidence.
- **Body size:** Cloudflare/Render standard edge allows ~`100 MB`; FastAPI validates `MAX_IMAGE_BYTES = 25 MiB` per file (max `10` pages), and mobile `imagePrep.ts` downscales photos before upload.

---

## 5. HTTPS & Post-Deploy Smoke Checks

```bash
# Replace with actual Render HTTPS URL
API="https://<your-service>.onrender.com"

# 1. TLS + Health check (expect HTTP 200, mock_ai=false, storage_backend=supabase)
curl -i "$API/health"

# 2. Strict auth check (expect HTTP 401)
curl -i "$API/api/scans"
curl -i "$API/api/scans?device_id=device-demo-local"

# 3. Verify security headers (expect nosniff, DENY, no-referrer, no-store on /api/)
curl -sI "$API/api/scans"
```

Confirm in Render Logs that `app.extractor` token-usage `INFO` lines appear after one controlled live test scan, and verify `rl:scan_global_day` increments in `public.rate_limit_buckets`.

---

## 6. Safe Rollback Procedure

1. **Application rollback:** In Render Dashboard → **Events / Deploys**, select the previous known-good deploy and click **Rollback**. (Because `kavach-api` is stateless with Supabase, rollbacks are immediate.)
2. **Spend-cap emergency stop:** Set `RATE_LIMIT_SCAN_GLOBAL_PER_DAY=1` (or pause the Render service) to stop paid Gemini/Sarvam calls immediately without deleting data.
3. **Database compatibility:** All Phase 1H/1I features are backward-compatible with existing `public.scans` and `public.devices` rows (zero destructive schema migrations).

---

## 7. Operator Retention Purge Procedure (Manual Only)

Render Dashboard **Shell / SSH is unavailable on the Free tier**. Run the retention purge manually from an **authorized operator machine** using the repository's `backend/` virtual environment with live Supabase credentials loaded (never commit or print credentials):

```bash
# Run from backend/ on an authorized operator machine
# 1. Dry-run preview (default — zero deletions, non-PII JSON summary)
python scripts/purge_expired_scans.py --dry-run --days 90

# 2. Live purge (requires ALL THREE flags against Supabase)
python scripts/purge_expired_scans.py --execute --confirm PURGE-EXPIRED-SCANS --allow-supabase --days 90
```

See [RETENTION_AND_RATE_LIMITS.md](RETENTION_AND_RATE_LIMITS.md) for `202 revoked_partial_cleanup` operator recovery SQL.

---

## 8. Standalone Android Preview Build (`mobile/eas.json`)

> **Placeholder guard:** `mobile/eas.json` intentionally sets `EXPO_PUBLIC_API_URL` to `https://REPLACE-WITH-RENDER-BACKEND.invalid` in both `preview` and `production` profiles. **You MUST replace this placeholder** with the live verified HTTPS Render URL before running `eas build`.
>
> **EAS environment precedence:** Profile-level `env` values in `mobile/eas.json` **override** EAS Dashboard environment variables. Setting `EXPO_PUBLIC_API_URL` only in the EAS Dashboard is **insufficient** while the placeholder remains in `mobile/eas.json` — update `EXPO_PUBLIC_API_URL` directly inside the selected `mobile/eas.json` profile (`preview` or `production`) before building. The EAS release guard intentionally fails closed if the placeholder remains.

- Do **not** build an APK before the Render HTTPS backend passes Section 5 smoke checks.
- **API base URL format (origin only):** `EXPO_PUBLIC_API_URL` must be the backend origin only — `https://<hostname>` (optional `:<port>` if applicable), with **no trailing slash**, **no query string or fragment** (`?` / `#`), and **no `/api` suffix or other path** (e.g., `https://your-service-hostname.example`, format illustration only).
- **EAS build-time URL guard:** `mobile/package.json` wires `eas-build-post-install` → `scripts/check-eas-release-env.mjs`, which compiles and invokes the real production `validateApiBaseUrl(..., { isDev: false })` and `parseUseMockEnv()` validators from `mobile/services/api.ts` (zero duplicated regexes). `eas-build-post-install` is used instead of `eas-build-pre-install` because `eas-build-pre-install` runs *before* `npm install`, when `typescript` is not yet present on EAS builders. The guard fails `preview`/`production` (and unknown non-`development` EAS profiles) before Gradle/Metro bundling without echoing URLs or credentials if `EXPO_PUBLIC_USE_MOCK` is `true` or `EXPO_PUBLIC_API_URL` is blank, non-HTTPS, placeholder, credential-bearing, or contains query/fragment components.
- **Development profile:** `eas.json`'s `development` profile intentionally omits `EXPO_PUBLIC_API_URL` (uses Metro/`.env`), allows local emulator HTTP (`http://10.0.2.2:8000`) when `__DEV__ === true`, and skips the release URL guard.
- **Runtime release enforcement:** Release builds (`__DEV__ === false`) enforce HTTPS, reject query strings/fragments, reject `example.{com,org,net}` and subdomains (while allowing unrelated domains such as `notexample.com`), reject placeholder/credential URLs with `CONFIG_ERROR`, and reject remote absolute `http://` media URLs in `resolveMediaUrl()` (preserving `https://` and local `file://` camera previews).
- **Android permissions & backup:** `mobile/app.json` disables Android `RECORD_AUDIO` across `expo-camera`, `expo-audio`, and `expo-image-picker` (and blocks `RECORD_AUDIO` via `expo-image-picker` `microphonePermission: false`), disables background playback service on `expo-audio`, and sets `configureAndroidBackup: false` on `expo-secure-store` to match `android.allowBackup: false`. Note that `android.permission.MODIFY_AUDIO_SETTINGS` (a normal, non-runtime permission) remains emitted unconditionally by `expo-audio@~58.0.12` for foreground audio routing. **Merged-manifest permission verification is not yet complete** and must be verified on the first actual prebuild/APK.
