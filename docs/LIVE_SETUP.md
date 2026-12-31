# Kavach Live-Service Setup Guide

This guide explains how to configure Kavach for live **Google Gemini Vision**, **Sarvam AI Bulbul V4 Flash Kannada TTS**, **Supabase Postgres & Storage**, and the **Expo SDK 58 mobile app** without leaking credentials or altering offline `MOCK_AI=true` safety.

> **Important Note on Loading `.env` Files:** `backend/app/config.py` reads environment variables via `os.getenv()` and does **not** automatically load `.env` with `python-dotenv`. When running the backend, always pass `--env-file .env` to `uvicorn` (or `set -a; source .env; set +a` in bash) so values in `backend/.env` take effect.

---

## 1. Security Model & Secret Placement

- **Server-only secrets (keep exclusively in `backend/.env`):**
  - `GEMINI_API_KEY`
  - `SARVAM_API_KEY`
  - `SUPABASE_SERVICE_ROLE_KEY`
- **Client-safe mobile variables (only in `mobile/.env`):**
  - `EXPO_PUBLIC_API_URL`
  - `EXPO_PUBLIC_USE_MOCK`
- **Never** expose Gemini, Sarvam, or Supabase keys via `EXPO_PUBLIC_*` variables. All cloud AI calls, storage uploads, signed URL generation, and Postgres writes happen strictly inside FastAPI.
- Both `backend/.env` and `mobile/.env` are ignored by root [`.gitignore`](../.gitignore). Never commit `.env`, redacted test photos (`eval/dataset/`), or `eval/ground_truth.json`.

---

## 2. Where to Obtain Credentials

1. **Google Gemini API (`GEMINI_API_KEY`):**
   - Go to **Google AI Studio** (`aistudio.google.com`) -> **Get API key** -> **Create API key**.
   - Default model configured in code: `gemini-3.5-flash-lite` (`GEMINI_MODEL`).
2. **Sarvam AI TTS (`SARVAM_API_KEY`):**
   - Go to **Sarvam AI Developer Dashboard** -> **API Subscription Keys**.
   - Used via `https://api.sarvam.ai/text-to-speech` with header `api-subscription-key` (`backend/app/tts.py`).
   - Default model and speaker: `bulbul:v4-flash` (`SARVAM_TTS_MODEL`) and `chaitra_kn_conversation` (`SARVAM_TTS_SPEAKER`).
3. **Supabase (`SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`):**
   - Open your **Supabase Project Dashboard** -> **Project Settings** -> **API**.
   - Copy **Project URL** -> `SUPABASE_URL` and the **`service_role`** secret -> `SUPABASE_SERVICE_ROLE_KEY` (never use the `anon` key in place of `service_role`, because RLS denies direct `anon` reads/writes).

---

## 3. Supabase Database & Storage Provisioning

1. **Apply Table & RLS Schema:**
   - Open Supabase Dashboard -> **SQL Editor**.
   - Paste and execute [`supabase/schema.sql`](../supabase/schema.sql).
   - Verify the `public.scans` table, `idx_scans_device_created_at` index, and restrictive RLS policies (`scans_deny_direct_*`) exist.
2. **Create Two Private Storage Buckets:**
   - Create **private** buckets in Supabase Storage (never public buckets, because lease/quote photos contain sensitive owner PII, rent, and deposit terms):
     - `scan-images` — max file size `5242880` bytes (5 MB); allowed MIME types `image/jpeg`, `image/png`, `image/webp`.
     - `kannada-audio` — max file size `10485760` bytes (10 MB); allowed MIME types `audio/wav`, `audio/mpeg`, `audio/mp3`.
   - Reference SQL snippet is included at the bottom of `supabase/schema.sql`.
3. **Automatic Local Fallback:**
   - Leaving either `SUPABASE_URL` or `SUPABASE_SERVICE_ROLE_KEY` blank automatically uses `LocalScanStore` (SQLite at `backend/.local/kavach.db` + disk media at `backend/.local/storage` served via `/api/media/{bucket}/{device_id}/{scan_id}/{filename}?device_id=<id>`).

---

## 4. Configuring `backend/.env`

```bash
cd backend
cp .env.example .env
```

Edit `backend/.env`:

```env
MOCK_AI=false
GEMINI_API_KEY=<your-gemini-api-key>
GEMINI_MODEL=gemini-3.5-flash-lite

SARVAM_API_KEY=<your-sarvam-api-key>
SARVAM_TTS_MODEL=bulbul:v4-flash
SARVAM_TTS_SPEAKER=chaitra_kn_conversation
SARVAM_TTS_PER_FINDING=false

SUPABASE_URL=https://<your-project-ref>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<your-supabase-service-role-key>
STORAGE_SIGNED_URL_TTL_SECONDS=3600
```

> **Credit-Saving Tip:** Keep `SARVAM_TTS_PER_FINDING=false` during smoke tests so each `/api/scan` calls Sarvam once for the overall Kannada summary rather than once per finding. If `SARVAM_API_KEY` is omitted while `MOCK_AI=false`, Gemini still runs live while Kannada TTS degrades safely to silent WAV / mobile `expo-speech` fallback.

Start the backend with `.env` loaded:

```bash
cd backend
source .venv/bin/activate
uvicorn app.main:app --env-file .env --host 0.0.0.0 --port 8000
```

---

## 5. Configuring `mobile/.env`

```bash
cd mobile
cp .env.example .env
```

Set `EXPO_PUBLIC_API_URL` according to where you run Expo:
- **iOS Simulator / Expo Web (same machine):** `http://localhost:8000`
- **Android Emulator:** `http://10.0.2.2:8000`
- **Physical Phone on Same Wi-Fi:** `http://<your-computer-lan-ip>:8000` (find local IP via `ipconfig` on Windows or `hostname -I` on Linux; do **not** commit your LAN IP to git) or an HTTPS tunnel URL (e.g., ngrok / Cloudflare Tunnel).
- Keep `EXPO_PUBLIC_USE_MOCK=false` when testing against the live backend.

Start Expo (SDK 58):

```bash
cd mobile
npx expo start
```

---

## 6. Switching Between Offline Mock Mode (`MOCK_AI=true`) and Live Mode

| Goal | `MOCK_AI` | API Keys Needed | Behavior |
|---|---|---|---|
| Automated CI / Offline UI/Rule Tests | `MOCK_AI=true` | None | Deterministic offline extractor fixtures, minimal silent WAV TTS fallback, zero external HTTP calls |
| Live Gemini only (local DB/disk, no Sarvam credits) | `MOCK_AI=false` | `GEMINI_API_KEY` only | Real Gemini Vision extraction + deterministic Python rules + local SQLite/disk storage + WAV/speech fallback |
| Full Live Stack | `MOCK_AI=false` | `GEMINI_API_KEY`, `SARVAM_API_KEY`, `SUPABASE_*` | Real Gemini extraction + deterministic rules + Sarvam Kannada WAV + Supabase Postgres & private signed URLs |

Wait to test live services until automated offline checks already pass:
- Backend offline gate: `cd backend && MOCK_AI=true pytest -q`
- Eval offline gate: `MOCK_AI=true python eval/run_eval.py --ground-truth eval/ground_truth.example.json --mock`

---

## 7. Step-by-Step Verification Checklist

1. **Backend Health (`GET /health`):**
   ```bash
   curl -s http://localhost:8000/health
   ```
   Confirm:
   - `"status": "ok"`
   - `"mock_ai": false` (when `MOCK_AI=false` and `GEMINI_API_KEY` is set)
   - `"storage_backend": "supabase"` (or `"local"` when Supabase vars are intentionally blank)
   *(Health output never prints secret keys or URLs.)*
2. **Legibility Gate (`POST /api/legibility`):**
   - Upload a sharp photo from mobile Camera screen; verify quick response (`is_legible: true`, `"Analyze Pages ->"`).
   - Upload an intentionally blurred/dark photo; verify amber quadrant overlay + `"Scan Anyway"` override.
3. **Full Scan Pipeline (`POST /api/scan`):**
   - Scan a sample shop lease or supplier quote from the phone.
   - Verify non-mock extraction, deterministic rules, summary Kannada audio URL (when `SARVAM_API_KEY` is set), and persistence across app restart (`GET /api/scans?device_id=<id>` and `GET /api/scans/{id}?device_id=<id>`).
   - In Supabase Dashboard, verify a new row in `public.scans`, compressed page JPEG(s) in `scan-images`, and WAV file(s) in `kannada-audio`.
4. **Live Evaluation Harness (Manual, Outside Automated CI):**
   ```bash
   MOCK_AI=false GEMINI_API_KEY=<key> python eval/run_eval.py --dataset eval/dataset --ground-truth eval/ground_truth.json --output eval/results.live.json
   ```

---

## 8. Common Configuration Errors & Troubleshooting

- **`/health` returns `"mock_ai": true` even after editing `backend/.env`:**
  - Cause: Started `uvicorn` without `--env-file .env` (or `.env` wasn't exported into the shell).
  - Fix: Run `uvicorn app.main:app --env-file .env --host 0.0.0.0 --port 8000`.
- **Mobile shows `"Backend URL not set"` (`CONFIG_ERROR`):**
  - Cause: `mobile/.env` has blank `EXPO_PUBLIC_API_URL` while `EXPO_PUBLIC_USE_MOCK=false`.
  - Fix: Set `EXPO_PUBLIC_API_URL` in `mobile/.env` and restart Expo with cache clear (`npx expo start -c`).
- **Physical phone times out reaching backend on LAN:**
  - Cause: Used `localhost` on device, backend bound to `127.0.0.1`, or Windows/macOS firewall blocks port `8000`.
  - Fix: Bind `uvicorn` to `--host 0.0.0.0`, use your host's LAN IP (or HTTPS tunnel) in `mobile/.env`, and allow TCP `8000` on your local firewall; if using `LocalScanStore` behind a tunnel, set `PUBLIC_BASE_URL` in `backend/.env`.
- **Sarvam audio falls back to mobile `expo-speech`:**
  - Cause: `SARVAM_API_KEY` is unset, speaker/model mismatch (use a `bulbul:v4-flash` persona ID such as `chaitra_kn_conversation`), text truncated >1500 chars, or transient network error (logged sanitized with status code and error category).
  - Fix: Confirm `SARVAM_API_KEY`, `SARVAM_TTS_MODEL=bulbul:v4-flash`, and speaker validity in Sarvam dashboard; check network reachability to `https://api.sarvam.ai/text-to-speech`.
- **502 `"Document extraction failed"` from `/api/scan`:**
  - Cause: Invalid `GEMINI_API_KEY`, unsupported `GEMINI_MODEL`, rate limit, or schema validation failure from Gemini. Server logs print only `Vision-LLM extraction failed: <ExceptionType>` without leaking keys.
- **`StorageError` / `"Failed to persist scan"` on Supabase mode:**
  - Cause: Forgot to run `supabase/schema.sql`, missing private buckets `scan-images` / `kannada-audio`, missing table privileges (`42501: permission denied for table scans` if `grant select, insert, update, delete on table public.scans to service_role;` was not applied), or used `anon` key instead of `service_role` key.
- **Android emulator API URL:**
  - Use `EXPO_PUBLIC_API_URL=http://10.0.2.2:8000` in `mobile/.env` when running on the Android emulator (host `127.0.0.1:8000` is reached as `10.0.2.2:8000` from the emulator).
- **Expo Web CORS error in browser console:**
  - Cause: Origin mismatch against `ALLOWED_ORIGINS`.
  - Fix: Add your exact origin (e.g., `http://localhost:8081`) to comma-separated `ALLOWED_ORIGINS` in `backend/.env`.

---

## 9. Live Integration Verification Status

- **Live verified (synthetic `shop_lease` document on `Pixel_5` emulator, Expo Go `58.0.7`):** OpenCV legibility (`POST /api/legibility`), Gemini `gemini-3.5-flash-lite` shop lease extraction, deterministic calculations (`₹25,000` printed vs. `₹39,670/mo` true monthly cost), Supabase Postgres + private `scan-images`/`kannada-audio` storage & signed URLs, Sarvam `bulbul:v4-flash` with `chaitra_kn_conversation` (`22.32 s` WAV), Android remote `expo-audio` playback (**Play → Pause → Resume**), and `wa.me` deep linking.
- **Not yet live verified:** `supplier_quote` Gemini extraction, combined fresh `POST /api/scan` with `chaitra_kn_conversation` (audio was verified via controlled backfill onto the existing scan), physical Android camera capture, and a representative real-world document benchmark (synthetic tests are **not** real-world benchmark validation).
