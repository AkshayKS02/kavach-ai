# Kavach — Workspace Rules

@[Design System](design/DESIGN.md)

## Product Context
**Kavach** is a mobile-first Kannada + English pre-signing working-capital risk and cost screener for Indian micro-entrepreneurs — combining multimodal vision extraction, deterministic MSME/lease rules, and Kannada audio. Target users may have low digital literacy or read primarily in Kannada, so clarity, calm visual hierarchy, and plain-spoken impact statements always outweigh legal jargon or screen density.

All Kavach findings are **commercial pre-signing risk flags**, never definitive legal advice or tax assessments.

## Monorepo Architecture
- `backend/` — Python 3.11+, FastAPI, Pydantic v2, OpenCV legibility gate, deterministic rule engine (`backend/app/rules/`), Supabase client, and tests.
- `mobile/` — React Native, Expo SDK 58 (TypeScript, Expo Router), centralized theme (`mobile/constants/theme.ts`), and typed API client.
- `supabase/` — Database schema (`schema.sql`) and Storage bucket configuration notes (`scan-images`, `kannada-audio`).
- `eval/` — Curated phone-photo benchmark dataset, ground truth, and evaluation scripts (`run_eval.py`).
- `design/` — Original Google Stitch design system (`DESIGN.md`) and exported screen references (`screens/`). Keep exported Stitch assets unmodified.

## Non-Negotiable Engineering Rules

1. **Never perform financial calculations using an LLM.** Cash-flow math (effective monthly rent, CAM, GST, locked deposit opportunity cost, totals) runs exclusively in deterministic Python.
2. **Never allow an LLM to independently determine statutory applicability.** Statutory eligibility and risk verdicts live exclusively in deterministic Python under `backend/app/rules/`.
3. **All financial calculations and rule checks must be deterministic Python.** Keep functions under `backend/app/rules/` pure, side-effect-free, and independent of FastAPI, Supabase, Gemini, or Sarvam clients.
4. **Every extracted numeric field must retain traceability to its source document.** Preserve `page_number`, `verbatim_quote`, and source bounding box so users can verify every figure against the photographed page.
5. **Bounding boxes must use `[y_min, x_min, y_max, x_max]`, normalized to `0–1000`.** Validate bounds before persistence. Represent omitted clauses with `null` (or link explicitly to the related anchor clause box) rather than fabricating coordinates.
6. **Handwritten overrides must be distinguished from printed clauses.** Extraction schemas and eval metrics must track handwritten overrides separately from printed terms.
7. **Kannada and English must both be supported.** Every user-facing string, alert, finding, counter-offer, and explanation must ship in both English (`EN`) and Kannada (`ಕನ್ನಡ`).
8. **All automated tests must work without live Gemini or Sarvam API calls.** Use `MOCK_AI=true` and local SQLite/disk fallback in automated tests and unattended Ralph loops so tests stay deterministic and never burn paid API credits.
9. **Never hardcode API keys, backend URLs, or LAN IP addresses.** Mobile reads `EXPO_PUBLIC_API_URL` from `mobile/.env`. Backend reads `GEMINI_API_KEY`, `SARVAM_API_KEY`, `SUPABASE_URL`, and `SUPABASE_SERVICE_ROLE_KEY` from `backend/.env`. Keep `.env.example` updated in both folders.
10. **Never commit `.env` files or credentials.** Never expose `SUPABASE_SERVICE_ROLE_KEY` to the mobile app. Never commit unredacted user documents, phone numbers, or real PII photos.
11. **Do not silently change the locked API contract in `PRD.md`.**
12. **Do not introduce additional document types or unnecessary features.** Prototype scope is strictly `shop_lease` and `supplier_quote`.

## Legal & Financial Correctness Rules
- **MSMED Act, 2006 Section 15:** Distinguish the **15-day default** period (when no written agreement specifies payment terms, measured from acceptance or deemed acceptance) from a **mutually agreed written payment period** (strictly capped at **45 days**). Do not treat invoice date as automatically equal to acceptance date. Note Sec 16/23 delayed-payment interest only as a statutory risk flag.
- **Income-tax Act, 2025 Section 37(2)(g):** Buyer-side deduction deferral applies to sums payable to **registered Micro or Small enterprise suppliers** (manufacturers/service providers) beyond Sec 15 timelines (no grace period between year-end and ITR filing due date).
- **Do not assume buyer's Udyam profile alone establishes statutory applicability.** `udyam_medium` and `trader_unregistered` (and pure wholesale/retail traders) must **not** be incorrectly treated as qualifying micro/small suppliers.
- **Flag ambiguity for human review:** When counterparty role (buyer vs. supplier), supplier Udyam category, or manufacturing/service status is unknown from the document, explicitly mark statutory applicability as ambiguous / needs human or CA review rather than hardcoding a definitive tax conclusion.
- **Disclaimer:** Always frame statutory checks as commercial risk flags, never definitive legal opinions or tax assessments.

## Stack, Mobile & UX Rules
- **Expo SDK Pin:** Pin to stable **Expo SDK 58** (do not use SDK 59 Beta). Use `expo-camera`, `expo-image-picker`, `expo-image-manipulator`, `expo-audio` (not deprecated `expo-av`), `expo-speech` fallback, and `react-native-svg` for tappable bounding-box overlays.
- **React Native Translation:** Treat `design/screens/` strictly as visual layout references. Implement every screen in pure React Native / Expo Flexbox using `mobile/constants/theme.ts` derived from `design/DESIGN.md`. Never copy web HTML/CSS (`<div>`, `<span>`, `px` stylesheets).
- **UX Corrections From Mockups:**
  - **Screen 2 (`Camera Capture & Legibility Gate`):** Use **"Analyze Pages →"** when legible; allow a secondary **"Scan Anyway"** override if blurry.
  - **Screen 3 (`Shop Lease Report`):** Tabs must actually filter (`All`, `Walk-Away Traps`, `Missing Clauses`).
  - **Screen 4 (`Clause Detail & Negotiation`):** Show **"Found on Page X"** for detected risky clauses and **"Related Clause on Page X · Term Missing"** for omissions.
- **Supabase Integration:** Use anonymous persistent `device_id` (no login flow). FastAPI handles all writes to Postgres (`scans` table) and Storage buckets (`scan-images`, `kannada-audio`).
- **Audio & TTS:** Use Sarvam AI **`bulbul:v4-flash`** in `backend/` with caching in `kannada-audio` (and graceful `MOCK_AI=true` / unset-key fallback). Mobile plays via `expo-audio` with on-device `expo-speech` fallback.
- **Visual Guardrails:** Warm off-white canvas (`#FAF9F6`), crisp white cards (`#FFFFFF`), `1px` `#E5E7EB` borders, `16px` radius, deep slate navy primary (`#1E3A5F`), semantic accents only (`#C62828` / `#FEE2E2`, `#B45309` / `#FEF3C7`, `#15803D` / `#DCFCE7`). **No gradients, no glassmorphism (`backdrop-blur`), no 3D icons, no `border-l-4` stripes, no heavy drop shadows.** Only the Camera viewfinder uses `#1A1C1E`. Enforce `minHeight: 48` / `minWidth: 48` touch targets, `16px+` body text with Kannada-safe line height (`1.5×–1.56×`), `tabular-nums`, and Indian comma grouping (`₹2,50,000`).

## Agent Coordination Rules (agtx + Ralph)
- Each `agtx` task must own clearly defined directories and run in its own isolated git worktree.
- Avoid simultaneous edits to shared files.
- **Backend owns Pydantic schemas** (`backend/app/schemas.py`).
- **Mobile owns TypeScript API types** (`mobile/types/api.ts`), independently matching `PRD.md`.
- Any API contract changes require explicit documentation in `PRD.md` and coordination across backend and mobile owners.
- Do not modify files owned by another task.
- Do not run multiple Ralph loops against the same working directory.
- Every task must run its specified acceptance commands before reporting completion.
- Never claim a task is complete merely because code has been generated.
- Bound Ralph loops to `10` iterations initially; stop and report blockers rather than altering tests or inventing unsupported behavior.
- Never edit `eval/ground_truth.json` solely to make scores pass.
- Require review before merging task branches back into `main`. Keep `main` clean as the integration base.

## Verification Gates
- **Backend rules & API:** `cd backend && MOCK_AI=true pytest -q` (and `cd backend && pytest -q` for Task 1)
- **Mobile:** `cd mobile && npx tsc --noEmit` (zero web HTML tags in `mobile/`)
- **Eval harness:** `python eval/run_eval.py --ground-truth eval/ground_truth.example.json --mock`
