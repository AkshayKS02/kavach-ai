#!/usr/bin/env python3
"""Offline-safe evaluation harness for the Kavach contract screening pipeline.

Compares Kavach (legibility -> extractor -> deterministic rules -> tts) against
a plain single-prompt LLM risk-check baseline on:
1. Financial field exact-match accuracy % (overall + handwritten subset)
2. Omission catch-rate % (Kavach deterministic rules vs. plain LLM baseline)
3. Stage-by-stage p50 / p95 latency (ms)

CRITICAL HONESTY RULE:
Mock runs (`--mock`, `MOCK_AI` not explicitly false, or missing `GEMINI_API_KEY`)
are ALWAYS labeled unmistakably as NOT live LLM benchmarks in both stdout
Markdown (`MODE: MOCK — NOT LIVE LLM BENCHMARK`) and `results.json`
(`"mode": "mock"`, `"is_live_llm_benchmark": false`).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import sys
import time
from typing import Any, Literal, Optional, Sequence, Union

import cv2
import numpy as np
from pydantic import BaseModel, ConfigDict, Field

_REPO_ROOT = Path(__file__).resolve().parent.parent
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.config import Settings, load_settings  # noqa: E402
from app.extractor import ImageInput, extract_document  # noqa: E402
from app.legibility import check_legibility_bytes  # noqa: E402
from app.rules.formatting import format_inr  # noqa: E402
from app.rules.lease_rules import evaluate_lease  # noqa: E402
from app.rules.models import LeaseExtraction, SupplierQuoteExtraction  # noqa: E402
from app.rules.quote_rules import evaluate_supplier_quote  # noqa: E402
from app.schemas import (  # noqa: E402
    BusinessProfile,
    CostBreakdown,
    DocType,
    Finding,
    FindingCategory,
)
from app.tts import synthesize_kannada  # noqa: E402

SCHEMA_VERSION = "1.0"
DEFAULT_GROUND_TRUTH = Path("eval/ground_truth.json")
DEFAULT_OUTPUT = Path("eval/results.json")

MOCK_BANNER = "MODE: MOCK — NOT LIVE LLM BENCHMARK"
LIVE_BANNER = "MODE: LIVE LLM BENCHMARK"

CANONICAL_OMISSION_IDS: dict[DocType, list[str]] = {
    DocType.SHOP_LEASE: [
        "lease-missing-deposit-refund-timeline",
        "lease-missing-bescom-submeter",
        "lease-unspecified-gst",
        "lease-missing-repair-split",
    ],
    DocType.SUPPLIER_QUOTE: [
        "quote-unspecified-gst",
        "quote-missing-damaged-return-window",
        "quote-missing-payment-timeline",
        "quote-exclusive-gst-rate-missing",
        "quote-high-advance-missing-sla",
    ],
}

CANONICAL_TRAP_IDS: dict[DocType, list[str]] = {
    DocType.SHOP_LEASE: [
        "lease-unilateral-forfeiture",
        "lease-high-escalation",
        "lease-moderate-escalation",
        "lease-arbitrary-eviction",
        "lease-uncapped-maintenance",
        "lease-handwritten-override",
    ],
    DocType.SUPPLIER_QUOTE: [
        "quote-payment-over-45-days",
        "quote-payment-over-45-review",
        "quote-payment-long-commercial",
        "quote-payment-unwritten-over-15-days",
        "quote-payment-unwritten-review",
        "quote-payment-written-status-unclear",
        "quote-high-nonrefundable-advance-no-sla",
        "quote-high-nonrefundable-advance",
        "quote-high-advance-refundability-unclear",
        "quote-handwritten-override",
    ],
}

_FALSY_ENV_VALUES = frozenset({"0", "false", "no", "off"})


# ---------------------------------------------------------------------------
# Ground-truth schema models
# ---------------------------------------------------------------------------
FieldValue = Union[float, int, str, bool, None]


class GroundTruthSample(BaseModel):
    """Validated ground-truth specification for one document sample."""

    model_config = ConfigDict(extra="forbid")

    sample_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    doc_type: DocType
    business_profile: BusinessProfile = BusinessProfile.UDYAM_MICRO
    synthetic: bool = False
    pages: int = Field(default=1, ge=1)
    image_files: list[str] = Field(default_factory=list)
    description: str = ""
    expected_financial_fields: dict[str, FieldValue] = Field(default_factory=dict)
    handwritten_fields: list[str] = Field(default_factory=list)
    expected_handwritten_override_keys: list[str] = Field(default_factory=list)
    expected_omissions: list[str] = Field(default_factory=list)
    expected_trap_ids: list[str] = Field(default_factory=list)
    expected_needs_human_review: Optional[bool] = None


class GroundTruthDataset(BaseModel):
    """Top-level ground-truth JSON file schema."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = SCHEMA_VERSION
    is_synthetic_example: bool = False
    notes: str = ""
    samples: list[GroundTruthSample] = Field(..., min_length=1)


# ---------------------------------------------------------------------------
# Gemini-schema-safe DTO for live plain-prompt baseline
# ---------------------------------------------------------------------------
class _BaselinePayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    detected_omissions: list[str] = Field(default_factory=list)
    detected_traps: list[str] = Field(default_factory=list)
    needs_human_review: Optional[bool] = None


@dataclass(frozen=True)
class BaselineResult:
    """Output of the plain-prompt LLM baseline risk check."""

    detected_omissions: set[str]
    detected_traps: set[str]
    needs_human_review: Optional[bool]
    latency_ms: float
    is_mock: bool
    label: str
    error: Optional[str] = None


@dataclass(frozen=True)
class EvalModeConfig:
    """Resolved runtime mode and settings preventing accidental live spend."""

    requested_live: bool
    settings: Settings
    warning: Optional[str] = None


# ---------------------------------------------------------------------------
# Mode resolution & image helpers
# ---------------------------------------------------------------------------
def resolve_eval_mode(force_mock: bool, environ: Optional[dict[str, str]] = None) -> EvalModeConfig:
    """Allow live Gemini calls ONLY when --mock is omitted, MOCK_AI is explicitly
    falsy (`false`/`0`/`no`/`off`), and GEMINI_API_KEY is non-empty.
    """
    env = os.environ if environ is None else environ

    if force_mock:
        return EvalModeConfig(
            requested_live=False,
            settings=Settings(
                mock_ai=True,
                gemini_api_key=None,
                sarvam_api_key=None,
            ),
        )

    mock_ai_raw = env.get("MOCK_AI")
    explicit_mock_false = (
        mock_ai_raw is not None and mock_ai_raw.strip().lower() in _FALSY_ENV_VALUES
    )
    gemini_key = (env.get("GEMINI_API_KEY") or "").strip()

    if not explicit_mock_false:
        note = (
            "MOCK_AI is not explicitly set to false; running in safe MOCK mode."
            if mock_ai_raw is None
            else "MOCK_AI is enabled; running in safe MOCK mode."
        )
        return EvalModeConfig(
            requested_live=False,
            settings=Settings(
                mock_ai=True,
                gemini_api_key=None,
                sarvam_api_key=None,
            ),
            warning=note,
        )

    if not gemini_key:
        return EvalModeConfig(
            requested_live=False,
            settings=Settings(
                mock_ai=True,
                gemini_api_key=None,
                sarvam_api_key=None,
            ),
            warning="GEMINI_API_KEY is unset; falling back to safe MOCK mode.",
        )

    base = load_settings() if environ is None else Settings(
        mock_ai=False,
        gemini_api_key=gemini_key,
        gemini_model=(env.get("GEMINI_MODEL") or "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite",
        sarvam_api_key=(env.get("SARVAM_API_KEY") or "").strip() or None,
    )
    return EvalModeConfig(
        requested_live=True,
        settings=base,
    )


def _infer_mime_type(path: Path) -> str:
    suffix = path.suffix.lower()
    return {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
    }.get(suffix, "image/jpeg")


def _make_synthetic_page_jpeg(sample_id: str, page_number: int, doc_type: DocType) -> bytes:
    """Create a deterministic high-contrast synthetic contract page JPEG in memory."""
    width, height = 800, 1000
    img = np.full((height, width, 3), 238, dtype=np.uint8)
    cv2.rectangle(img, (24, 24), (width - 24, height - 24), (25, 25, 25), 3)
    cv2.line(img, (width // 2, 24), (width // 2, height - 24), (80, 80, 80), 1)
    if doc_type == DocType.SHOP_LEASE:
        lines = [
            f"SYNTHETIC SHOP LEASE - PAGE {page_number}",
            f"REF: {sample_id}",
            "1. Monthly Base Rent: Rs. 22,000/- [edit: 25,000]",
            "2. Security Deposit: Rs. 2,50,000/-",
            "3. CAM & Maintenance: Rs. 3,500/-",
            "4. Annual Escalation: 15% on renewal",
            "5. Termination: 15 days notice",
        ]
    else:
        lines = [
            f"SYNTHETIC SUPPLIER QUOTE - PAGE {page_number}",
            f"REF: {sample_id}",
            "1. Quoted Total Amount: Rs. 42,000/-",
            "2. Freight / Packing: Rs. 0/-",
            "3. Payment Terms: Net 90 days from invoice date",
            "4. Late balance interest: 24% p.a.",
            "5. GST & Returns: unspecified",
        ]
    y = 74
    while y < height - 50:
        text = lines[(y // 40) % len(lines)]
        cv2.putText(
            img,
            text,
            (44, y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.66,
            (18, 18, 18),
            2,
            cv2.LINE_AA,
        )
        y += 38
    ok, encoded = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
    if not ok:
        raise RuntimeError("failed to encode synthetic JPEG page")
    return encoded.tobytes()


def load_sample_images(
    sample: GroundTruthSample,
    dataset_dir: Optional[Path],
    allow_synthetic: bool,
) -> tuple[list[ImageInput], bool]:
    """Load sample images safely from `dataset_dir` or generate synthetic pages in mock mode.

    Returns `(images, used_synthetic_images)`.
    """
    if dataset_dir is not None and sample.image_files:
        root = dataset_dir.resolve()
        if not root.is_dir():
            raise FileNotFoundError(f"dataset directory does not exist: {dataset_dir}")
        images: list[ImageInput] = []
        for idx, rel_name in enumerate(sample.image_files, start=1):
            candidate = (root / rel_name).resolve()
            try:
                candidate.relative_to(root)
            except ValueError as exc:
                raise ValueError(
                    f"image_files entry '{rel_name}' escapes dataset directory"
                ) from exc
            if not candidate.is_file():
                raise FileNotFoundError(
                    f"missing image file '{rel_name}' for sample '{sample.sample_id}'"
                )
            images.append(
                ImageInput(
                    data=candidate.read_bytes(),
                    content_type=_infer_mime_type(candidate),
                    page_number=idx,
                )
            )
        return images, False

    if not allow_synthetic:
        raise FileNotFoundError(
            f"live mode requires real image files under --dataset for sample '{sample.sample_id}'"
        )

    page_count = max(sample.pages, len(sample.image_files), 1)
    synth_images = [
        ImageInput(
            data=_make_synthetic_page_jpeg(sample.sample_id, page_num, sample.doc_type),
            content_type="image/jpeg",
            page_number=page_num,
        )
        for page_num in range(1, page_count + 1)
    ]
    return synth_images, True


# ---------------------------------------------------------------------------
# Scoring helpers
# ---------------------------------------------------------------------------
def values_exact_match(expected: FieldValue, actual: FieldValue, tol: float = 1e-6) -> bool:
    """Compare expected vs actual field values without conflating bool and int."""
    if expected is None or actual is None:
        return expected is None and actual is None
    if isinstance(expected, bool) or isinstance(actual, bool):
        return isinstance(expected, bool) and isinstance(actual, bool) and expected is actual
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        if not (math.isfinite(float(expected)) and math.isfinite(float(actual))):
            return False
        return math.isclose(float(expected), float(actual), rel_tol=0.0, abs_tol=tol)
    return str(expected).strip().lower() == str(actual).strip().lower()


def percentile_ms(values: Sequence[float], pct: float) -> Optional[float]:
    """Compute percentile using linear interpolation (pure stdlib, handles n>=1)."""
    if not values:
        return None
    if not (0.0 <= pct <= 100.0):
        raise ValueError("pct must be between 0 and 100")
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return round(ordered[0], 3)
    rank = (pct / 100.0) * (len(ordered) - 1)
    low = int(math.floor(rank))
    high = int(math.ceil(rank))
    if low == high:
        return round(ordered[low], 3)
    weight = rank - low
    interpolated = ordered[low] + weight * (ordered[high] - ordered[low])
    return round(interpolated, 3)


def summarize_latencies(values: Sequence[float]) -> dict[str, Any]:
    if not values:
        return {"p50_ms": None, "p95_ms": None, "min_ms": None, "max_ms": None, "n": 0}
    return {
        "p50_ms": percentile_ms(values, 50.0),
        "p95_ms": percentile_ms(values, 95.0),
        "min_ms": round(min(values), 3),
        "max_ms": round(max(values), 3),
        "n": len(values),
    }


def _safe_pct(numerator: int, denominator: int) -> Optional[float]:
    if denominator <= 0:
        return None
    return round((numerator / denominator) * 100.0, 2)


def extract_canonical_fields(
    doc_type: DocType,
    data: Union[LeaseExtraction, SupplierQuoteExtraction],
    printed_monthly_cost: float,
    true_monthly_cost: float,
    effective_base_value: float,
) -> dict[str, FieldValue]:
    """Project extracted + rule-computed values onto flat comparable field names."""
    if doc_type == DocType.SHOP_LEASE:
        assert isinstance(data, LeaseExtraction)
        return {
            "base_monthly_rent": data.base_monthly_rent,
            "effective_base_monthly_rent": effective_base_value,
            "cam_monthly": data.effective_amount("cam_monthly")[0],
            "security_deposit": data.effective_amount("security_deposit")[0],
            "annual_escalation_pct": data.annual_escalation_pct,
            "eviction_notice_days": data.eviction_notice_days,
            "deposit_refund_days": data.deposit_refund_days,
            "gst_treatment": data.gst_treatment.value,
            "printed_monthly_cost": printed_monthly_cost,
            "true_monthly_cost": true_monthly_cost,
        }

    assert isinstance(data, SupplierQuoteExtraction)
    return {
        "quoted_amount": data.quoted_amount,
        "effective_quoted_amount": effective_base_value,
        "freight_or_packing_fee": data.effective_amount("freight_or_packing_fee")[0],
        "payment_days": data.payment_days,
        "has_written_agreement": data.has_written_agreement,
        "gst_treatment": data.gst_treatment.value,
        "damaged_return_window_days": data.damaged_return_window_days,
        "printed_monthly_cost": printed_monthly_cost,
        "true_monthly_cost": true_monthly_cost,
    }


# ---------------------------------------------------------------------------
# Baseline plain-prompt LLM risk check
# ---------------------------------------------------------------------------
def _run_mock_baseline(sample: GroundTruthSample) -> BaselineResult:
    """Deterministic offline mock baseline simulating a naive single-prompt LLM.

    Intentionally catches prominent explicit traps and at most obvious omissions
    while missing silent/statutory omissions that deterministic rules catch.
    """
    t0 = time.perf_counter()
    if sample.doc_type == DocType.SHOP_LEASE:
        omissions = {"lease-missing-deposit-refund-timeline"}
        traps = {"lease-unilateral-forfeiture", "lease-high-escalation"}
        needs_review: Optional[bool] = False
    else:
        omissions = set()
        traps = {"quote-payment-over-45-review"}
        needs_review = False
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return BaselineResult(
        detected_omissions=omissions,
        detected_traps=traps,
        needs_human_review=needs_review,
        latency_ms=round(elapsed_ms, 3),
        is_mock=True,
        label="mock_baseline_not_live_llm",
    )


def _run_live_baseline(
    images: list[ImageInput],
    sample: GroundTruthSample,
    settings: Settings,
) -> BaselineResult:
    """Run a plain single-prompt Gemini risk check without Kavach deterministic rules."""
    t0 = time.perf_counter()
    omission_ids = CANONICAL_OMISSION_IDS[sample.doc_type]
    trap_ids = CANONICAL_TRAP_IDS[sample.doc_type]
    prompt = (
        f"Review this Indian commercial {sample.doc_type.value} document as a single plain "
        "pass and list which risk traps and missing clauses/omissions are present.\n"
        f"Map any omissions ONLY to these canonical IDs when applicable: {omission_ids}.\n"
        f"Map any traps ONLY to these canonical IDs when applicable: {trap_ids}.\n"
        "Set needs_human_review to true if a CA or lawyer should verify anything."
    )
    try:
        from google import genai
        from google.genai import types

        contents: list[Any] = [prompt]
        for idx, img in enumerate(images, start=1):
            contents.append(f"Page {idx}:")
            contents.append(types.Part.from_bytes(data=img.data, mime_type=img.content_type))

        client = genai.Client(api_key=settings.gemini_api_key)
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=contents,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=_BaselinePayload,
                temperature=0.0,
            ),
        )
        raw_text = getattr(response, "text", None)
        if not raw_text:
            raise RuntimeError("Baseline LLM returned an empty response")
        parsed = _BaselinePayload.model_validate_json(raw_text)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        allowed_omissions = set(omission_ids)
        allowed_traps = set(trap_ids)
        return BaselineResult(
            detected_omissions={x.strip() for x in parsed.detected_omissions if x.strip() in allowed_omissions},
            detected_traps={x.strip() for x in parsed.detected_traps if x.strip() in allowed_traps},
            needs_human_review=parsed.needs_human_review,
            latency_ms=round(elapsed_ms, 3),
            is_mock=False,
            label=f"live_plain_prompt:{settings.gemini_model}",
        )
    except Exception as exc:  # noqa: BLE001 — record baseline failure cleanly
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return BaselineResult(
            detected_omissions=set(),
            detected_traps=set(),
            needs_human_review=None,
            latency_ms=round(elapsed_ms, 3),
            is_mock=False,
            label=f"live_plain_prompt:{settings.gemini_model}",
            error=f"{type(exc).__name__}: baseline LLM call failed",
        )


# ---------------------------------------------------------------------------
# Per-sample evaluation
# ---------------------------------------------------------------------------
def _build_audio_summary_text(
    doc_type: DocType,
    title: str,
    cost_breakdown: CostBreakdown,
    findings: list[Finding],
) -> tuple[str, str]:
    """Compose bilingual summary copy for the TTS stage without importing FastAPI."""
    walk_away_count = sum(1 for f in findings if f.category == FindingCategory.WALK_AWAY_TRAP)
    missing_count = sum(1 for f in findings if f.category == FindingCategory.MISSING_CLAUSE)
    needs_review = any(f.needs_human_review for f in findings)

    printed_fmt = format_inr(cost_breakdown.printed_monthly_cost)
    true_fmt = format_inr(cost_breakdown.true_monthly_cost)

    if doc_type == DocType.SHOP_LEASE:
        en_parts = [
            f"{title}: Printed rent is ₹{printed_fmt} per month, "
            f"while true monthly cost is ₹{true_fmt} per month."
        ]
        kn_parts = [
            f"{title}: ಮುದ್ರಿತ ಮಾಸಿಕ ಬಾಡಿಗೆ ₹{printed_fmt}, "
            f"ಆದರೆ ನಿಜವಾದ ಮಾಸಿಕ ವೆಚ್ಚ ₹{true_fmt} ಆಗಿದೆ."
        ]
    else:
        en_parts = [
            f"{title}: Printed quote total is ₹{printed_fmt}, "
            f"and confirmed total value is ₹{true_fmt}."
        ]
        kn_parts = [
            f"{title}: ಮುದ್ರಿತ ಕೊಟೇಶನ್ ಒಟ್ಟು ಮೊತ್ತ ₹{printed_fmt}, "
            f"ಮತ್ತು ದೃಢಪಟ್ಟ ಒಟ್ಟು ಮೊತ್ತ ₹{true_fmt} ಆಗಿದೆ."
        ]

    if walk_away_count > 0 or missing_count > 0:
        en_parts.append(
            f"Found {walk_away_count} walk-away trap(s) and {missing_count} missing clause(s)."
        )
        kn_parts.append(
            f"{walk_away_count} ದೊಡ್ಡ ಅಪಾಯಗಳು ಮತ್ತು {missing_count} ಬಿಟ್ಟುಹೋದ ಷರತ್ತುಗಳು ಪತ್ತೆಯಾಗಿವೆ."
        )
    else:
        en_parts.append("No walk-away traps or missing required clauses were flagged.")
        kn_parts.append("ಯಾವುದೇ ದೊಡ್ಡ ಅಪಾಯಗಳು ಅಥವಾ ಬಿಟ್ಟುಹೋದ ಷರತ್ತುಗಳು ಪತ್ತೆಯಾಗಿಲ್ಲ.")

    if needs_review:
        en_parts.append("Some items need human or CA review before signing.")
        kn_parts.append("ಸಹಿ ಮಾಡುವ ಮೊದಲು ಕೆಲವು ಅಂಶಗಳಿಗೆ ಸಿಎ ಅಥವಾ ತಜ್ಞರ ಪರಿಶೀಲನೆ ಅಗತ್ಯವಿದೆ.")

    return " ".join(en_parts), " ".join(kn_parts)


def evaluate_sample(
    sample: GroundTruthSample,
    dataset_dir: Optional[Path],
    mode_cfg: EvalModeConfig,
) -> dict[str, Any]:
    """Run Kavach pipeline + baseline on one ground-truth sample and score it."""
    allow_synthetic = not mode_cfg.requested_live
    images, used_synthetic_images = load_sample_images(
        sample=sample,
        dataset_dir=dataset_dir,
        allow_synthetic=allow_synthetic,
    )

    # Stage 1: Local OpenCV legibility gate
    t_leg_start = time.perf_counter()
    page_legibility = [
        check_legibility_bytes(img.data, page_number=img.page_number).model_dump(mode="json")
        for img in images
    ]
    legibility_ms = round((time.perf_counter() - t_leg_start) * 1000.0, 3)

    # Stage 2: Extractor (mock fixture or live Gemini)
    t_ext_start = time.perf_counter()
    extracted = extract_document(images, doc_type=sample.doc_type, settings=mode_cfg.settings)
    extractor_ms = round((time.perf_counter() - t_ext_start) * 1000.0, 3)

    # Stage 3: Deterministic rule engine + summary composition
    t_rules_start = time.perf_counter()
    if sample.doc_type == DocType.SHOP_LEASE:
        assert isinstance(extracted.data, LeaseExtraction)
        findings, cashflow = evaluate_lease(
            extracted.data,
            business_profile=sample.business_profile,
            annual_opportunity_cost_rate=mode_cfg.settings.deposit_opportunity_cost_rate,
        )
        cost_breakdown = cashflow.breakdown
        effective_base_val = cashflow.effective_base_rent
    else:
        assert isinstance(extracted.data, SupplierQuoteExtraction)
        findings, cost_breakdown = evaluate_supplier_quote(
            extracted.data,
            business_profile=sample.business_profile,
        )
        effective_base_val = extracted.data.effective_amount("quoted_amount")[0]

    summary_en, summary_kn = _build_audio_summary_text(
        doc_type=sample.doc_type,
        title=extracted.title,
        cost_breakdown=cost_breakdown,
        findings=findings,
    )
    rules_ms = round((time.perf_counter() - t_rules_start) * 1000.0, 3)

    # Stage 4: Kannada TTS (mock silent WAV or live Sarvam)
    t_tts_start = time.perf_counter()
    tts_res = synthesize_kannada(summary_kn, settings=mode_cfg.settings)
    tts_ms = round((time.perf_counter() - t_tts_start) * 1000.0, 3)

    total_ms = round(legibility_ms + extractor_ms + rules_ms + tts_ms, 3)

    # Plain-prompt LLM baseline
    if mode_cfg.requested_live and not extracted.is_mock:
        baseline = _run_live_baseline(images, sample, mode_cfg.settings)
    else:
        baseline = _run_mock_baseline(sample)

    # Score financial fields
    actual_fields = extract_canonical_fields(
        doc_type=sample.doc_type,
        data=extracted.data,
        printed_monthly_cost=cost_breakdown.printed_monthly_cost,
        true_monthly_cost=cost_breakdown.true_monthly_cost,
        effective_base_value=effective_base_val,
    )
    field_checks: dict[str, dict[str, Any]] = {}
    matched_total = 0
    hw_matched = 0
    hw_set = set(sample.handwritten_fields)
    for field_name, expected_val in sample.expected_financial_fields.items():
        actual_val = actual_fields.get(field_name)
        is_match = values_exact_match(expected_val, actual_val)
        if is_match:
            matched_total += 1
            if field_name in hw_set:
                hw_matched += 1
        field_checks[field_name] = {
            "expected": expected_val,
            "actual": actual_val,
            "exact_match": is_match,
            "is_handwritten": field_name in hw_set,
        }

    override_keys_actual = set(extracted.data.handwritten_overrides.keys())
    override_keys_expected = set(sample.expected_handwritten_override_keys)
    override_flags_matched = len(override_keys_expected & override_keys_actual)

    # Score omissions, traps, and human-review flag (deduplicate preserving order
    # so accidental repeats in ground truth cannot skew denominators).
    kavach_omissions = {f.id for f in findings if f.is_omission}
    kavach_traps = {f.id for f in findings if not f.is_omission}
    kavach_needs_review = any(f.needs_human_review for f in findings)

    expected_omissions = list(dict.fromkeys(sample.expected_omissions))
    expected_omission_set = set(expected_omissions)
    kavach_caught_omissions = sorted(expected_omission_set & kavach_omissions)
    kavach_missed_omissions = sorted(expected_omission_set - kavach_omissions)
    baseline_caught_omissions = sorted(expected_omission_set & baseline.detected_omissions)
    baseline_missed_omissions = sorted(expected_omission_set - baseline.detected_omissions)

    expected_traps = list(dict.fromkeys(sample.expected_trap_ids))
    expected_trap_set = set(expected_traps)
    kavach_caught_traps = sorted(expected_trap_set & kavach_traps)
    baseline_caught_traps = sorted(expected_trap_set & baseline.detected_traps)

    review_match: Optional[bool] = None
    if sample.expected_needs_human_review is not None:
        review_match = kavach_needs_review == sample.expected_needs_human_review

    return {
        "sample_id": sample.sample_id,
        "title": sample.title,
        "doc_type": sample.doc_type.value,
        "business_profile": sample.business_profile.value,
        "synthetic_ground_truth": sample.synthetic,
        "used_synthetic_images": used_synthetic_images,
        "extractor_is_mock": extracted.is_mock,
        "baseline_is_mock": baseline.is_mock,
        "baseline_label": baseline.label,
        "baseline_error": baseline.error,
        "tts_is_mock": tts_res.is_mock,
        "tts_audio_bytes": len(tts_res.audio_bytes) if tts_res.audio_bytes else 0,
        "audio_summary_en": summary_en,
        "legibility": {
            "all_legible": all(item["is_legible"] for item in page_legibility),
            "pages": page_legibility,
        },
        "financial_fields": {
            "matched": matched_total,
            "total": len(sample.expected_financial_fields),
            "accuracy_pct": _safe_pct(matched_total, len(sample.expected_financial_fields)),
            "handwritten_matched": hw_matched,
            "handwritten_total": len(hw_set),
            "handwritten_accuracy_pct": _safe_pct(hw_matched, len(hw_set)),
            "override_flags_matched": override_flags_matched,
            "override_flags_total": len(override_keys_expected),
            "details": field_checks,
        },
        "omissions": {
            "expected": expected_omissions,
            "kavach_caught": kavach_caught_omissions,
            "kavach_missed": kavach_missed_omissions,
            "kavach_catch_rate_pct": _safe_pct(len(kavach_caught_omissions), len(expected_omissions)),
            "baseline_caught": baseline_caught_omissions,
            "baseline_missed": baseline_missed_omissions,
            "baseline_catch_rate_pct": _safe_pct(len(baseline_caught_omissions), len(expected_omissions)),
        },
        "traps": {
            "expected": expected_traps,
            "kavach_caught": kavach_caught_traps,
            "baseline_caught": baseline_caught_traps,
            "expected_needs_human_review": sample.expected_needs_human_review,
            "kavach_needs_human_review": kavach_needs_review,
            "human_review_match": review_match,
        },
        "latency_ms": {
            "legibility": legibility_ms,
            "extractor": extractor_ms,
            "rules": rules_ms,
            "tts": tts_ms,
            "total": total_ms,
            "baseline": baseline.latency_ms,
        },
    }


def _aggregate_mode(sample_results: list[dict[str, Any]]) -> tuple[Literal["mock", "live"], bool]:
    all_live = bool(sample_results) and all(
        (not item["extractor_is_mock"]) and (not item["baseline_is_mock"])
        for item in sample_results
    )
    return ("live", True) if all_live else ("mock", False)


def _aggregate_tts_mode(sample_results: list[dict[str, Any]]) -> Literal["mock", "live", "mixed"]:
    flags = {bool(item["tts_is_mock"]) for item in sample_results}
    if flags == {True}:
        return "mock"
    if flags == {False}:
        return "live"
    return "mixed"


def run_evaluation(
    ground_truth_path: Path,
    dataset_dir: Optional[Path] = None,
    force_mock: bool = False,
    environ: Optional[dict[str, str]] = None,
) -> tuple[dict[str, Any], Optional[str]]:
    """Load ground truth, run Kavach + baseline across samples, and return results dict."""
    if not ground_truth_path.is_file():
        raise FileNotFoundError(f"ground-truth file not found: {ground_truth_path}")

    dataset = GroundTruthDataset.model_validate_json(ground_truth_path.read_text(encoding="utf-8"))
    mode_cfg = resolve_eval_mode(force_mock=force_mock, environ=environ)

    sample_results = [
        evaluate_sample(sample=sample, dataset_dir=dataset_dir, mode_cfg=mode_cfg)
        for sample in dataset.samples
    ]

    mode, is_live = _aggregate_mode(sample_results)
    tts_mode = _aggregate_tts_mode(sample_results)

    fin_matched = sum(s["financial_fields"]["matched"] for s in sample_results)
    fin_total = sum(s["financial_fields"]["total"] for s in sample_results)
    hw_matched = sum(s["financial_fields"]["handwritten_matched"] for s in sample_results)
    hw_total = sum(s["financial_fields"]["handwritten_total"] for s in sample_results)
    ov_matched = sum(s["financial_fields"]["override_flags_matched"] for s in sample_results)
    ov_total = sum(s["financial_fields"]["override_flags_total"] for s in sample_results)

    om_total = sum(len(s["omissions"]["expected"]) for s in sample_results)
    om_kavach = sum(len(s["omissions"]["kavach_caught"]) for s in sample_results)
    om_baseline = sum(len(s["omissions"]["baseline_caught"]) for s in sample_results)
    om_kavach_pct = _safe_pct(om_kavach, om_total)
    om_baseline_pct = _safe_pct(om_baseline, om_total)
    om_delta_pct = (
        round(om_kavach_pct - om_baseline_pct, 2)
        if om_kavach_pct is not None and om_baseline_pct is not None
        else None
    )

    trap_total = sum(len(s["traps"]["expected"]) for s in sample_results)
    trap_kavach = sum(len(s["traps"]["kavach_caught"]) for s in sample_results)
    trap_baseline = sum(len(s["traps"]["baseline_caught"]) for s in sample_results)
    rev_items = [s["traps"]["human_review_match"] for s in sample_results if s["traps"]["human_review_match"] is not None]
    rev_matched = sum(1 for item in rev_items if item is True)
    baseline_error_count = sum(1 for s in sample_results if s["baseline_error"] is not None)

    disclaimer = (
        "MOCK RUN — NOT A LIVE LLM BENCHMARK. Extractor and plain-prompt baseline used "
        "deterministic offline fixtures; only local OpenCV legibility, deterministic rules, "
        "and timing instrumentation executed."
        if not is_live
        else (
            "LIVE LLM BENCHMARK — Extractor and plain-prompt baseline called live Gemini API "
            "on real dataset images."
        )
    )

    results: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "mode": mode,
        "is_live_llm_benchmark": is_live,
        "mode_banner": LIVE_BANNER if is_live else MOCK_BANNER,
        "disclaimer": disclaimer,
        "tts_mode": tts_mode,
        "ground_truth_path": str(ground_truth_path),
        "dataset_dir": str(dataset_dir) if dataset_dir is not None else None,
        "is_synthetic_example": dataset.is_synthetic_example,
        "sample_count": len(sample_results),
        "metrics": {
            "financial_accuracy": {
                "overall": {
                    "matched": fin_matched,
                    "total": fin_total,
                    "accuracy_pct": _safe_pct(fin_matched, fin_total),
                },
                "handwritten_subset": {
                    "matched": hw_matched,
                    "total": hw_total,
                    "accuracy_pct": _safe_pct(hw_matched, hw_total),
                    "override_flags_matched": ov_matched,
                    "override_flags_total": ov_total,
                },
            },
            "omission_catch_rate": {
                "kavach_deterministic": {
                    "caught": om_kavach,
                    "total": om_total,
                    "catch_rate_pct": om_kavach_pct,
                },
                "baseline_plain_llm": {
                    "caught": om_baseline,
                    "total": om_total,
                    "catch_rate_pct": om_baseline_pct,
                },
                "delta_pct": om_delta_pct,
            },
            "trap_detection": {
                "kavach_deterministic": {
                    "caught": trap_kavach,
                    "total": trap_total,
                    "catch_rate_pct": _safe_pct(trap_kavach, trap_total),
                },
                "baseline_plain_llm": {
                    "caught": trap_baseline,
                    "total": trap_total,
                    "catch_rate_pct": _safe_pct(trap_baseline, trap_total),
                },
                "human_review_flag_accuracy": {
                    "matched": rev_matched,
                    "total": len(rev_items),
                    "accuracy_pct": _safe_pct(rev_matched, len(rev_items)),
                },
            },
            "latency_ms": {
                stage: summarize_latencies([s["latency_ms"][stage] for s in sample_results])
                for stage in ("legibility", "extractor", "rules", "tts", "total")
            },
            "baseline_latency_ms": summarize_latencies(
                [s["latency_ms"]["baseline"] for s in sample_results]
            ),
            "baseline_error_count": baseline_error_count,
        },
        "samples": sample_results,
    }
    return results, mode_cfg.warning


def _fmt_pct(value: Optional[float]) -> str:
    return "N/A" if value is None else f"{value:.1f}%"


def _fmt_ms(value: Optional[float]) -> str:
    return "N/A" if value is None else f"{value:.2f}"


def render_markdown_report(results: dict[str, Any]) -> str:
    """Format evaluation results as a clear, honestly labeled Markdown report."""
    fin = results["metrics"]["financial_accuracy"]
    om = results["metrics"]["omission_catch_rate"]
    traps = results["metrics"]["trap_detection"]
    lat = results["metrics"]["latency_ms"]
    base_lat = results["metrics"]["baseline_latency_ms"]

    baseline_tag = " (mock)" if not results["is_live_llm_benchmark"] else ""
    baseline_errors = results["metrics"].get("baseline_error_count", 0)
    lines = [
        f"> **{results['mode_banner']}**",
        f"> {results['disclaimer']}",
        "",
        f"- **Ground truth:** `{results['ground_truth_path']}` "
        f"(samples: `{results['sample_count']}`, synthetic_example: `{results['is_synthetic_example']}`)",
        f"- **TTS mode:** `{results['tts_mode']}` | **is_live_llm_benchmark:** `{str(results['is_live_llm_benchmark']).lower()}`"
        + (f" | **baseline_errors:** `{baseline_errors}`" if baseline_errors else ""),
        "",
        "## Accuracy & Omission Catch-Rate",
        "",
        "| Metric | Score | Counts |",
        "|---|---:|---:|",
        f"| Financial exact-match (overall) | {_fmt_pct(fin['overall']['accuracy_pct'])} | "
        f"{fin['overall']['matched']}/{fin['overall']['total']} |",
        f"| Financial exact-match (handwritten subset) | {_fmt_pct(fin['handwritten_subset']['accuracy_pct'])} | "
        f"{fin['handwritten_subset']['matched']}/{fin['handwritten_subset']['total']} "
        f"(flags: {fin['handwritten_subset']['override_flags_matched']}/{fin['handwritten_subset']['override_flags_total']}) |",
        f"| Omission catch-rate — Kavach deterministic | {_fmt_pct(om['kavach_deterministic']['catch_rate_pct'])} | "
        f"{om['kavach_deterministic']['caught']}/{om['kavach_deterministic']['total']} |",
        f"| Omission catch-rate — Baseline plain LLM{baseline_tag} | {_fmt_pct(om['baseline_plain_llm']['catch_rate_pct'])} | "
        f"{om['baseline_plain_llm']['caught']}/{om['baseline_plain_llm']['total']} |",
        f"| Trap detection — Kavach vs Baseline{baseline_tag} | "
        f"{_fmt_pct(traps['kavach_deterministic']['catch_rate_pct'])} vs {_fmt_pct(traps['baseline_plain_llm']['catch_rate_pct'])} | "
        f"{traps['kavach_deterministic']['caught']}/{traps['kavach_deterministic']['total']} vs "
        f"{traps['baseline_plain_llm']['caught']}/{traps['baseline_plain_llm']['total']} |",
        "",
        "## Stage-by-Stage Latency (ms)",
        "",
        "| Stage | p50 (ms) | p95 (ms) | n |",
        "|---|---:|---:|---:|",
    ]
    for stage in ("legibility", "extractor", "rules", "tts", "total"):
        row = lat[stage]
        lines.append(
            f"| {stage} | {_fmt_ms(row['p50_ms'])} | {_fmt_ms(row['p95_ms'])} | {row['n']} |"
        )
    lines.append(
        f"| baseline (plain prompt{', mock' if not results['is_live_llm_benchmark'] else ''}) | "
        f"{_fmt_ms(base_lat['p50_ms'])} | {_fmt_ms(base_lat['p95_ms'])} | {base_lat['n']} |"
    )

    lines.extend(
        [
            "",
            "## Per-Sample Summary",
            "",
            "| Sample | Type | Financial | Omissions (Kavach / Base) | Legible | Total (ms) |",
            "|---|---|---:|---:|---|---:|",
        ]
    )
    for sample in results["samples"]:
        ff = sample["financial_fields"]
        om_s = sample["omissions"]
        lines.append(
            f"| `{sample['sample_id']}` | `{sample['doc_type']}` | "
            f"{ff['matched']}/{ff['total']} ({_fmt_pct(ff['accuracy_pct'])}) | "
            f"{len(om_s['kavach_caught'])}/{len(om_s['expected'])} / "
            f"{len(om_s['baseline_caught'])}/{len(om_s['expected'])} | "
            f"{'yes' if sample['legibility']['all_legible'] else 'no'} | "
            f"{_fmt_ms(sample['latency_ms']['total'])} |"
        )

    return "\n".join(lines)


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Evaluate Kavach pipeline accuracy, omission catch-rate, and latency."
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=None,
        help="Optional directory containing document images referenced by ground truth.",
    )
    parser.add_argument(
        "--ground-truth",
        type=Path,
        default=DEFAULT_GROUND_TRUTH,
        help="Path to ground-truth JSON file (default: eval/ground_truth.json).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Output JSON path for raw evaluation metrics (default: eval/results.json).",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Force deterministic offline MOCK mode (never calls live AI/TTS APIs).",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    try:
        results, warning = run_evaluation(
            ground_truth_path=args.ground_truth,
            dataset_dir=args.dataset,
            force_mock=args.mock,
        )
    except Exception as exc:  # noqa: BLE001 — clean CLI error output
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if warning:
        print(f"WARNING: {warning}", file=sys.stderr)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(render_markdown_report(results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
