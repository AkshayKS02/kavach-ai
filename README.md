# Kavach — Vernacular Pre-Signing Working-Capital & Contract Risk Screener

Kavach is a mobile-first **Kannada + English** pre-signing contract risk and true-cost screener built for Indian micro-founders and shop owners. It pairs phone-camera document capture and legibility gating with multimodal structured extraction, a deterministic Python financial and statutory rule engine, Kannada audio explanations, and 1-tap WhatsApp counter-offer scripts.

> **Scope & Legal Disclaimer:** Kavach produces commercial risk flags and statutory pointers (MSMED Act, 2006 Section 15 and Income-tax Act, 2025 Section 37(2)(g)) to prompt review before signing. It is **not** formal legal, tax, or Chartered Accountant advice, and never makes definitive tax determinations without verified buyer/supplier eligibility facts.

---

## Supported Document Types

1. **`shop_lease` (11-Month Shop Rental Agreements):**
   - Computes **true effective monthly cost** (printed rent + handwritten rent overrides + CAM/maintenance + GST where explicitly specified + annual opportunity cost on locked security deposits, default 12%/yr) without silently inventing unspecified GST rates.
   - Screens for walk-away traps and missing clauses (unilateral deposit forfeiture, `>10%` annual escalation, `<30`-day arbitrary eviction, uncapped CAM pass-through, missing deposit refund timeline, missing electricity/BESCOM sub-meter terms, unspecified GST inclusivity, missing major-vs-minor repair split).
2. **`supplier_quote` (B2B Supplier Quotes & Purchase Orders):**
   - Computes total effective quote outflow (without mislabeling one-off totals as monthly) and flags hidden pricing/GST omissions, missing damaged-lot return windows, and `>50%` advances (distinguishing explicit non-refundability from unknown refundability).
   - Evaluates payment-window and statutory risk context while keeping buyer profile (`udyam_micro`, `udyam_small`, `udyam_medium`, `trader_unregistered`) separate from supplier eligibility and flagging ambiguous cases for human/CA verification.

---

## Architecture & Technology Stack

| Directory | Stack | Responsibility |
|---|---|---|
| [`design/`](design/DESIGN.md) | Google Stitch exports | Visual design system (`DESIGN.md`) and 4 HTML/PNG mobile screen references |
| [`backend/`](backend/) | Python 3.11+, FastAPI, Pydantic v2, OpenCV, Pillow, `google-genai`, `httpx`, `supabase` | Image legibility gate, Vision-LLM structured extraction, **pure deterministic rules & cash-flow engine** (`backend/app/rules/`), Sarvam Kannada TTS (`bulbul:v4-flash`), Postgres/Storage client with SQLite/local fallback |
| [`mobile/`](mobile/) | React Native, Expo SDK 58 (`expo-router`, `expo-camera`, `expo-image-picker`, `expo-image-manipulator`, `expo-audio`, `expo-speech`, `expo-font`, `expo-crypto`, `react-native-svg`) | Bilingual EN/ಕನ್ನಡ UI (`Inter` + `Noto Sans Kannada`), anonymous persistent `device_id`, client-side 1600px JPEG compression, bounding-box inspection, Kannada audio + speech fallback, WhatsApp launch |
| [`supabase/`](supabase/schema.sql) | Postgres + Storage | `public.scans` schema, RLS policies (backend-only via service role), private `scan-images` and `kannada-audio` bucket definitions |
| [`eval/`](eval/) | Python evaluation harness | Offline mock & live benchmark harness measuring financial exact-match (including handwritten overrides), omission catch-rate vs. plain-prompt baseline, and per-stage p50/p95 latency |

### Strict Architectural Split
- **Vision-LLM (`backend/app/extractor.py`)** only extracts structured fields, handwritten overrides, verbatim quotes, and normalized `[y_min, x_min, y_max, x_max]` (`0–1000`) bounding boxes.
- **Deterministic Python (`backend/app/rules/`)** owns all cash-flow math, omission detection, severity policy (`critical` / `warning` / `safe`), and statutory applicability checks.

---

## Prerequisites

- **Backend & Eval:** Python `>= 3.11` (declared in `backend/pyproject.toml`; note local sandbox verification also ran on Python `3.10.12`), `pip`
- **Mobile:** Node.js `>= 20`, `npm`, Expo CLI / Expo Go (SDK 58) for device preview
- **Optional Live Services (not required for `MOCK_AI=true`):**
  - Google Gemini API key (`GEMINI_API_KEY`)
  - Sarvam AI API key (`SARVAM_API_KEY`)
  - Supabase project (`SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`)

---

## Quick Start (3-Command Local Workflow)

For full credential provisioning (Google Gemini, Sarvam AI, Supabase) and live-mode troubleshooting, see [`docs/LIVE_SETUP.md`](docs/LIVE_SETUP.md).

### 1. Backend (FastAPI + Rule Engine)
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"   # or: pip install -r requirements.txt
cp .env.example .env      # keeps MOCK_AI=true and local SQLite/disk fallback by default
uvicorn app.main:app --env-file .env --host 0.0.0.0 --port 8000
```

### 2. Mobile (Expo SDK 58)
```bash
cd mobile
npm install
cp .env.example .env      # set EXPO_PUBLIC_API_URL=http://<your-local-ip>:8000 or EXPO_PUBLIC_USE_MOCK=true
npx expo start
```

### 3. Evaluation Harness (Offline Mock Run)
```bash
MOCK_AI=true python eval/run_eval.py --ground-truth eval/ground_truth.example.json --mock
```

> To run a manual **live** benchmark against redacted photos under `eval/dataset/` (gitignored):
> `MOCK_AI=false GEMINI_API_KEY=<your-key> python eval/run_eval.py --dataset eval/dataset --ground-truth eval/ground_truth.json --output eval/results.live.json`

---

## Environment Variables

Never commit `backend/.env` or `mobile/.env`, and never hardcode LAN IPs or credentials in source files.

### Backend (`backend/.env.example`)
| Variable | Default / Notes |
|---|---|
| `MOCK_AI` | `true` — disables live Gemini and Sarvam calls and uses deterministic mock fixtures + silent WAV fallback |
| `GEMINI_API_KEY` | Blank by default; required only when `MOCK_AI=false` |
| `GEMINI_MODEL` | `gemini-2.5-flash` |
| `SARVAM_API_KEY` | Blank by default; optional for live Kannada audio synthesis (`bulbul:v4-flash`) |
| `SARVAM_TTS_MODEL` | `bulbul:v4-flash` |
| `SARVAM_TTS_SPEAKER` | `anushka` |
| `SARVAM_TTS_PER_FINDING` | `false` |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | Blank by default; triggers automatic SQLite + local-disk fallback |
| `STORAGE_SIGNED_URL_TTL_SECONDS` | `3600` |
| `ALLOWED_ORIGINS` | `http://localhost:8081,http://localhost:19006,http://localhost:3000` |
| `DEPOSIT_OPPORTUNITY_COST_RATE` | `0.12` |
| `LOCAL_DB_PATH`, `LOCAL_STORAGE_DIR`, `PUBLIC_BASE_URL` | Optional local fallback overrides |

### Mobile (`mobile/.env.example`)
| Variable | Default / Notes |
|---|---|
| `EXPO_PUBLIC_API_URL` | Blank by default; FastAPI base URL (e.g., `http://localhost:8000` for simulator or your LAN URL in `mobile/.env`) |
| `EXPO_PUBLIC_USE_MOCK` | `false` — keeps live mode strict (`CONFIG_ERROR` surfaced if `EXPO_PUBLIC_API_URL` is blank); set `true` for offline demo mode |

---

## Automated Testing (`MOCK_AI=true`)

All automated checks run completely offline with zero live Gemini, Sarvam, or Supabase network calls:

```bash
# Backend compile + rule, legibility, and FastAPI integration tests
python3 -m compileall -q backend/app backend/tests
cd backend && MOCK_AI=true pytest -q

# Mobile TypeScript + Wave 1/Wave 2 verification checks
cd mobile && npx tsc --noEmit && node scripts/verify-wave1.mjs && node scripts/verify-wave2.mjs

# Evaluation harness mock run + unit tests
MOCK_AI=true python eval/run_eval.py --ground-truth eval/ground_truth.example.json --mock
MOCK_AI=true pytest -q -W error eval/test_eval.py
```

---

## Supabase Setup

1. Run [`supabase/schema.sql`](supabase/schema.sql) in the Supabase SQL Editor to create `public.scans`, indexes, and restrictive RLS policies (denying direct anon/client table access so all persistence goes through FastAPI using `SUPABASE_SERVICE_ROLE_KEY`).
2. Create two **private** Storage buckets as documented in `supabase/schema.sql`:
   - `scan-images` (`5242880` bytes / 5 MB max; `image/jpeg`, `image/png`, `image/webp`)
   - `kannada-audio` (`10485760` bytes / 10 MB max; `audio/wav`, `audio/mpeg`, `audio/mp3`)
3. If `SUPABASE_URL` or `SUPABASE_SERVICE_ROLE_KEY` is omitted, the backend automatically uses `LocalScanStore` (SQLite + local disk) and serves private media via `/api/media/...?device_id=<id>`.

---

## API Endpoints Overview

- `GET /health` — Service health and active store/mock status.
- `POST /api/legibility` — Multipart `file` + `page_number`; checks full-frame and quadrant OpenCV Laplacian blur and brightness (25 MiB upload ceiling -> `413`).
- `POST /api/scan` — Multipart `files[]` + `device_id`, `doc_type`, `business_profile`, `language`; runs extraction, deterministic rules, cash-flow math, optional Kannada TTS, image compression, and persistence; returns `ScanReport`.
- `GET /api/scans?device_id=<id>` — Lists `ScanSummary` records scoped strictly to `device_id`.
- `GET /api/scans/{scan_id}?device_id=<id>` — Fetches full `ScanReport` with cross-device isolation (`404` on mismatch).
- `GET /api/media/{bucket}/{owner_device_id}/{scan_id}/{filename}?device_id=<id>` — Local-fallback media endpoint (enforces `device_id` match; returns `404` when Supabase storage is active).

---

## Known Limitations & Untested Integrations

- **No Live External Smoke Tests Run Yet:** Live Gemini (`gemini-2.5-flash`) extraction, Sarvam `bulbul:v4-flash` Kannada audio synthesis (`anushka` speaker / WAV playback), and live Supabase Postgres/Storage signed URLs have not been exercised end-to-end against real credentials.
- **No Physical Device / Simulator Run Yet:** `mobile/` has been verified with `tsc --noEmit` and Node verification scripts, not yet interactively tested on Android/iOS Expo Go for `expo-camera`, `expo-image-manipulator`, bundled Kannada font rendering, `expo-audio`, or `wa.me` deep linking.
- **Mock Eval Results Are Not Live LLM Benchmarks:** Metrics emitted by `--mock` runs verify the harness, rule engine, and telemetry against deterministic fixtures only; live omission catch-rate benchmarks require real redacted phone photos under `eval/dataset/` and `eval/ground_truth.json`.
- **Python Runtime Note:** Backend declares `requires-python >= 3.11`; automated WSL verification ran cleanly under Python `3.10.12` (`MOCK_AI=true`).
