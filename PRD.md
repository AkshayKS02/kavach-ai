# Kavach — Prototype PRD & Verification Spec

## Context
Read `AGENTS.md` and `design/DESIGN.md` before writing code.
Goal: Build a complete, runnable hackathon prototype of Kavach (Vernacular Pre-Signing Risk & Cost Screener for Indian micro-founders) in Kannada + English covering 2 document types: `shop_lease` and `supplier_quote`.

---

## Locked API Contract (Do Not Deviate — Enables Parallel Backend & Mobile Work)

### 1. `POST /api/legibility` (multipart `file`, `page_number`)
```json
{
  "is_legible": false,
  "blur_score": 42.5,
  "brightness_score": 118.0,
  "problem_quadrant": "bottom_right",
  "message_en": "Bottom-right region is blurry — retake clearly before scanning.",
  "message_kn": "ಕೆಳ-ಬಲ ಭಾಗ ಮಸುಕಾಗಿದೆ — ಸ್ಕ್ಯಾನ್ ಮಾಡುವ ಮೊದಲು ಸ್ಪಷ್ಟವಾಗಿ ಫೋಟೋ ತೆಗೆಯಿರಿ."
}
```

(`problem_quadrant` enum: `null | "top_left" | "top_right" | "bottom_left" | "bottom_right" | "full_page"`)

### 2. `POST /api/scan` (multipart `files[]`, form fields: `device_id`, `doc_type`, `business_profile`, `language`)

* `doc_type`: `"shop_lease" | "supplier_quote"`
* `business_profile`: `"udyam_micro" | "udyam_small" | "udyam_medium" | "trader_unregistered"`
* Response (`ScanReport` — also returned by `GET /api/scans/{id}`):

```json
{
  "id": "uuid",
  "device_id": "string",
  "title": "Jayanagar Bakery Shop Lease",
  "doc_type": "shop_lease",
  "business_profile": "udyam_micro",
  "created_at": "2026-12-26T16:00:00Z",
  "image_urls": ["https://..."],
  "audio_summary_url": "https://...",
  "audio_summary_text_en": "string",
  "audio_summary_text_kn": "string",
  "cost_breakdown": {
    "printed_monthly_cost": 25000,
    "true_monthly_cost": 31450,
    "currency": "INR",
    "add_ons": [
      { "label": "+₹3,500 CAM", "amount": 3500 },
      { "label": "+₹2,950 locked deposit cost", "amount": 2950 }
    ]
  },
  "findings": [
    {
      "id": "finding-1",
      "category": "walk_away_trap",
      "is_omission": false,
      "title_en": "Unilateral Deposit Forfeiture",
      "title_kn": "ಏಕಪಕ್ಷೀಯ ಠೇವಣಿ ಕಡಿತ",
      "summary_en": "Landlord can deduct arbitrary painting & repair charges.",
      "summary_kn": "ಮಾಲೀಕರು ಮನಬಂದಂತೆ ಬಣ್ಣ ಮತ್ತು ದುರಸ್ತಿ ವೆಚ್ಚ ಕಡಿತಗೊಳಿಸಬಹುದು.",
      "explanation_en": "string",
      "explanation_kn": "string",
      "page_number": 1,
      "verbatim_quote": "6. Security Deposit: ...",
      "bbox": [310, 120, 420, 880],
      "statutory_ref": null,
      "counter_offer_en": "Sir, I am ready to sign...",
      "counter_offer_kn": "ಸರ್, ನಾನು ಒಪ್ಪಂದಕ್ಕೆ ಸಹಿ ಹಾಕಲು ಸಿದ್ಧನಿದ್ದೇನೆ...",
      "audio_url": "https://..."
    }
  ]
}
```

(`category` enum: `"walk_away_trap" | "missing_clause" | "negotiate"`. `bbox` is normalized `[y_min, x_min, y_max, x_max]` in `0..1000` or `null`. `page_number` is `int | null` (`>= 1` when present) and `verbatim_quote` is `string | null` for unanchored omissions. Optional `Finding` flags with default `false`: `is_handwritten_override` (`boolean`) and `needs_human_review` (`boolean`).)

(`CostBreakdown` keeps `printed_monthly_cost` / `true_monthly_cost` field names for both document types: for `supplier_quote`, they represent total quote value rather than a recurring monthly cost. `printed_monthly_cost` preserves the **pre-override printed base** (`base_monthly_rent` or `quoted_amount`); when a handwritten override increases the base, an explicit positive `+₹X handwritten ... override` add-on is appended, while a downward override keeps `CostAddOn.amount >= 0`, records the signed delta in internal cash-flow metadata, and sets `true_monthly_cost` to the effective lower total.)

### 3. `GET /api/scans?device_id=<id>`

Returns array of scan summaries (`id`, `title`, `doc_type`, `created_at`, `walk_away_count`, `missing_count`, `true_monthly_cost`, `status_badge`).

(`status_badge` enum: `"critical" | "warning" | "safe"`. Canonical policy: `walk_away_count >= 1` → `"critical"`; else any other actionable finding (`missing_count >= 1` or any `negotiate` finding) → `"warning"`; else `"safe"`.)

---

## Tasks & Hard Verification Gates

### Task 1: `backend-rules` (No dependencies)

Scope:

* `supabase/schema.sql` (`scans` table + RLS/bucket setup notes for `scan-images`, `kannada-audio`).
* `backend/pyproject.toml` or `requirements.txt`, `backend/.env.example`.
* `backend/app/schemas.py` matching the Locked API Contract above using Pydantic v2.
* `backend/app/legibility.py`: OpenCV Laplacian variance across full frame + 4 quadrants (`top_left`, `top_right`, `bottom_left`, `bottom_right`) and brightness check.
* `backend/app/rules/cashflow.py`: Deterministic true monthly cost calculator (base rent + CAM/maintenance + commercial GST + opportunity cost of locked deposit at configurable annual rate, default 12%/yr).
* `backend/app/rules/lease_rules.py`: Deterministic checks for 11-month shop leases:
  * Walk-away traps: unilateral deposit forfeiture, >10% annual escalation, arbitrary eviction (<30d notice), uncapped maintenance pass-through.
  * Omissions: missing deposit refund timeline, missing electricity/BESCOM sub-meter terms, silent on GST inclusivity, missing major-vs-minor repair split.
* `backend/app/rules/quote_rules.py`: Deterministic checks for B2B supplier quotes/POs:
  * **Statutory check (commercial risk flag, NOT legal/tax advice):**
    * **MSMED Act, 2006 Sec 15:** Distinguish the **15-day default** payment period (when **no written agreement** specifies payment terms, counted from acceptance or deemed acceptance — not automatically the invoice date) from a **mutually agreed written payment period** capped at **45 days** maximum. Flag >45-day clauses (e.g., Net 60/Net 90) and note Sec 16/23 compound-interest exposure (3× RBI bank rate, non-deductible) only as a statutory risk flag.
    * **Income-tax Act, 2025 Sec 37(2)(g):** Buyer-side deduction deferral applies to sums payable to **qualifying registered Micro or Small enterprise suppliers** (manufacturers/service providers) beyond the Sec 15 limit (no grace period between year-end and ITR filing due date).
    * **Eligibility & role correctness:** Do **NOT** assume the user's/buyer's `business_profile` alone establishes statutory applicability. `udyam_medium` and `trader_unregistered` (and pure wholesale/retail traders) must **NOT** be treated as qualifying micro/small suppliers. If the counterparty role (buyer vs. supplier), supplier Udyam registration, or manufacturing/service classification is unknown or ambiguous from the document, **flag it for human/CA review** rather than hardcoding a definitive legal or tax assessment.
  * Pricing/omission traps: GST exclusivity unspecified, no damaged-lot return window, >50% non-refundable advance without delivery SLA.
* `backend/tests/test_rules.py` & `backend/tests/test_legibility.py`: Unit tests using synthetic OpenCV images (sharp vs. quadrant-blurred) and rule edge cases (including `udyam_micro` vs `udyam_small` vs `udyam_medium` vs `trader_unregistered`, written vs. no-written-agreement Sec 15 timelines, ambiguous supplier eligibility needing human review, and Net 90 terms).

**Done Gate:**

```bash
cd backend && pytest -q
```

All tests pass with zero warnings/errors and zero external network calls.

---

### Task 2: `mobile-ui` (No dependencies)

Scope:

* Initialize `mobile/` with Expo SDK 58 + Expo Router (TypeScript) + `mobile/.env.example`.
* Create `mobile/constants/theme.ts` from `design/DESIGN.md` and `mobile/constants/i18n.ts` (EN/KN strings).
* Create `mobile/types/api.ts` matching the Locked API Contract and `mobile/services/mockData.ts`.
* Build all 4 screens + History tab matching `design/screens/` in pure React Native Flexbox:
  1. Home Dashboard (EN/KN pill toggle, `Profile: Udyam Micro Unit ▾` modal picker switching `business_profile`, 2 primary scan cards, Recent Scans list, bottom tab bar).
  2. Camera Capture & Legibility Gate (`expo-camera` + `expo-image-picker`, amber quadrant blur overlay + warning banner, multi-page thumbnail strip, "Analyze Pages →" CTA + secondary "Scan Anyway" override when blurry).
  3. Report Screen (sticky Kannada audio player via `expo-audio` with `expo-speech` fallback, scanned document card with tappable `react-native-svg` bounding boxes scaled from 0–1000 coords, True Effective Monthly Cost comparison card, functional filter tabs `All` / `Walk-Away Traps` / `Missing Clauses`).
  4. Clause Detail & Negotiation Screen (dynamic header `Found on Page X` vs `Related Clause on Page X · Term Missing`, highlighted verbatim quote, plain explanation + Kannada audio button, editable polite counter-offer box, 1-tap `wa.me` WhatsApp CTA + Copy button).
  5. History Tab showing saved scans.

**Done Gate:**

```bash
cd mobile && npx tsc --noEmit
```

Exits 0 with zero TypeScript errors and zero web HTML tags (`<div>`, `<span>`) in `mobile/`.

---

### Task 3: `backend-api-integrations` (Depends on: Task 1)

Scope:

* `backend/app/extractor.py`: `google-genai` structured JSON extractor for `shop_lease` and `supplier_quote` returning extracted numeric fields, verbatim spans, handwritten override flags, and normalized `[y_min, x_min, y_max, x_max]` (0–1000) bounding boxes. Support `MOCK_AI=true` env flag for deterministic offline tests.
* `backend/app/tts.py`: Sarvam AI Bulbul V4 Flash (`bulbul:v4-flash`) Kannada TTS generator returning WAV/MP3 bytes, with graceful fallback when `SARVAM_API_KEY` is unset or `MOCK_AI=true`.
* `backend/app/db.py`: Supabase Postgres + Storage (`scan-images`, `kannada-audio`) client with automatic SQLite/local-disk fallback when `SUPABASE_URL` is unset so tests and local dev never crash.
* `backend/app/main.py`: FastAPI app exposing `GET /health`, `POST /api/legibility`, `POST /api/scan`, `GET /api/scans`, `GET /api/scans/{id}` with CORS enabled.
* `backend/tests/test_api.py`: FastAPI `TestClient` integration tests running end-to-end with `MOCK_AI=true`.

**Done Gate:**

```bash
cd backend && MOCK_AI=true pytest -q
```

All unit + API integration tests pass.

---

### Task 4: `eval-harness` (Depends on: Task 1, Task 3)

Scope:

* `eval/ground_truth.example.json`: Schema and 2 realistic entries (1 `shop_lease` with handwritten rent override + omitted refund timeline; 1 `supplier_quote` with Net 90 credit trap).
* `eval/run_eval.py`: CLI script taking `--dataset eval/dataset --ground-truth eval/ground_truth.json [--mock]`. Runs Kavach (`legibility` → `extractor` → `rules` → `tts`) AND a baseline plain-prompt LLM risk check on each sample, computes:
  1. Financial field exact-match accuracy % (overall + handwritten subset)
  2. Omission catch-rate % (Kavach deterministic rule engine vs. baseline plain LLM)
  3. Stage-by-stage p50 / p95 latency (ms)
  Writes formatted Markdown table to stdout and raw metrics to `eval/results.json`.

**Done Gate:**

```bash
python eval/run_eval.py --ground-truth eval/ground_truth.example.json --mock
```

Exits 0 and writes valid `eval/results.json`.

---

### Task 5: `mobile-backend-wire` (Depends on: Task 2, Task 3)

Scope:

* Implement `mobile/services/api.ts` using `EXPO_PUBLIC_API_URL` and a persisted anonymous `device_id` (`expo-crypto` + AsyncStorage), with an optional `EXPO_PUBLIC_USE_MOCK=false` switch for offline demo safety.
* Wire Home Dashboard, History, Camera Legibility Gate (`POST /api/legibility`), Scan Submission (`POST /api/scan`), Report Screen (`GET /api/scans/{id}`), and `expo-audio` playback to live backend responses.
* Ensure image compression via `expo-image-manipulator` (max width 1600px, JPEG 0.85) before upload so mobile uploads stay fast without destroying legibility.

**Done Gate:**

```bash
cd mobile && npx tsc --noEmit
```

Exits 0; root `README.md` updated with exact 3-command local run instructions for backend, mobile, and eval.
