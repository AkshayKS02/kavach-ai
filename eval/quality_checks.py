#!/usr/bin/env python3
"""Phase 1H automated quality checks for Kavach rules, grounding, localization, and confidence.

Zero paid LLM calls. Always distinguishes synthetic cases from real user documents
and never overwrites `eval/results.json`.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
import sys
from typing import Any, Optional, Sequence

_REPO_ROOT = Path(__file__).resolve().parent.parent
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.rules.confidence import build_field_confidences  # noqa: E402
from app.rules.lease_rules import evaluate_lease  # noqa: E402
from app.rules.models import LeaseExtraction, SupplierQuoteExtraction  # noqa: E402
from app.rules.quote_rules import evaluate_supplier_quote  # noqa: E402
from app.schemas import BusinessProfile, ConfidenceLevel, DocType, FieldConfidence, Finding  # noqa: E402

DEFAULT_PHASE1H_CASES = Path("eval/synthetic_phase1h_cases.json")
DEFAULT_PHASE1H_OUTPUT = Path("eval/results_phase1h.json")

FORBIDDEN_KANNADA_INTERNAL_TOKENS: tuple[str, ...] = (
    "base_monthly_rent",
    "cam_monthly",
    "security_deposit",
    "annual_escalation_pct",
    "eviction_notice_days",
    "deposit_refund_days",
    "lock_in_months",
    "lock_in_scope",
    "quoted_amount",
    "freight_or_packing_fee",
    "payment_days",
    "damaged_return_window_days",
    "supplier_udyam_registered",
    "supplier_enterprise_tier",
    "supplier_activity_type",
    "udyam_micro",
    "udyam_small",
    "udyam_medium",
    "trader_unregistered",
    "pure_trader",
    "service_provider",
    "tenant_only",
    "landlord_only",
    "shop_lease",
    "supplier_quote",
    "walk_away_trap",
    "missing_clause",
)

_SNAKE_CASE_RE = re.compile(r"\b[a-z]{3,}_[a-z]{2,}(?:_[a-z0-9]+)*\b")


def is_valid_bbox(box: Optional[Sequence[int]]) -> bool:
    """Return True if box is a valid normalized [y_min, x_min, y_max, x_max] box in 0..1000."""
    if box is None or len(box) != 4:
        return False
    y_min, x_min, y_max, x_max = box
    if not all(isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 1000 for v in box):
        return False
    return y_min < y_max and x_min < x_max


def compute_bbox_iou(box_a: Sequence[int], box_b: Sequence[int]) -> float:
    """Compute Intersection-over-Union (IoU) between two normalized [y1, x1, y2, x2] boxes."""
    if not is_valid_bbox(box_a) or not is_valid_bbox(box_b):
        return 0.0
    y1 = max(box_a[0], box_b[0])
    x1 = max(box_a[1], box_b[1])
    y2 = min(box_a[2], box_b[2])
    x2 = min(box_a[3], box_b[3])
    inter_h = max(0, y2 - y1)
    inter_w = max(0, x2 - x1)
    inter = inter_h * inter_w
    area_a = (box_a[2] - box_a[0]) * (box_a[3] - box_a[1])
    area_b = (box_b[2] - box_b[0]) * (box_b[3] - box_b[1])
    union = area_a + area_b - inter
    return round(inter / union, 6) if union > 0 else 0.0


def check_missing_clause_evidence(
    findings: list[Finding],
    expected_unanchored_ids: Sequence[str] = (),
) -> list[str]:
    """Return violation messages if omission findings carry invalid or tangential anchors."""
    violations: list[str] = []
    unanchored = set(expected_unanchored_ids)
    for f in findings:
        if f.bbox is not None and not is_valid_bbox(f.bbox):
            violations.append(f"{f.id}: invalid bbox {f.bbox}")
        if f.id in unanchored:
            if f.page_number is not None or f.verbatim_quote is not None or f.bbox is not None:
                violations.append(
                    f"{f.id}: omission must remain unanchored (got page={f.page_number}, "
                    f"quote={f.verbatim_quote!r}, bbox={f.bbox})"
                )
    return violations


def check_kannada_localization(findings: list[Finding]) -> list[str]:
    """Detect leaked internal snake_case identifiers or enum tokens inside Kannada copy."""
    violations: list[str] = []
    for f in findings:
        kn_blob = " ".join([f.title_kn, f.summary_kn, f.explanation_kn, f.counter_offer_kn])
        lower = kn_blob.lower()
        for token in FORBIDDEN_KANNADA_INTERNAL_TOKENS:
            if token in lower:
                violations.append(f"{f.id}: Kannada text leaked forbidden token '{token}'")
        for match in _SNAKE_CASE_RE.findall(kn_blob):
            violations.append(f"{f.id}: Kannada text leaked snake_case token '{match}'")
    return violations


def check_localization_parity(findings: list[Finding]) -> list[str]:
    """Verify every finding has non-empty EN and KN copy across all user-facing fields."""
    violations: list[str] = []
    for f in findings:
        for pair in (
            ("title", f.title_en, f.title_kn),
            ("summary", f.summary_en, f.summary_kn),
            ("explanation", f.explanation_en, f.explanation_kn),
            ("counter_offer", f.counter_offer_en, f.counter_offer_kn),
        ):
            field_name, en_val, kn_val = pair
            if not en_val.strip():
                violations.append(f"{f.id}: empty {field_name}_en")
            if not kn_val.strip():
                violations.append(f"{f.id}: empty {field_name}_kn")
    return violations


def check_confidence_invariants(confidences: list[FieldConfidence]) -> list[str]:
    """Verify hard M-5 invariants: missing != high, handwritten/low/unclear -> needs_review."""
    violations: list[str] = []
    for fc in confidences:
        if not fc.value_present and fc.level == ConfidenceLevel.HIGH:
            violations.append(f"{fc.field_name}: missing value reported as HIGH confidence")
        if fc.source == "handwritten" and not fc.needs_review:
            violations.append(f"{fc.field_name}: handwritten field missing needs_review=True")
        if fc.source == "handwritten" and fc.level == ConfidenceLevel.HIGH:
            violations.append(f"{fc.field_name}: handwritten field must be capped below HIGH")
        if fc.source == "unclear" and fc.level in (ConfidenceLevel.HIGH, ConfidenceLevel.MEDIUM):
            violations.append(f"{fc.field_name}: unclear field must be LOW or MISSING")
        if fc.level == ConfidenceLevel.LOW and not fc.needs_review:
            violations.append(f"{fc.field_name}: LOW confidence field missing needs_review=True")
    return violations


def check_numeric_expectations(
    expected: dict[str, float],
    actual: dict[str, Optional[float]],
    tol: float = 1e-6,
) -> list[str]:
    violations: list[str] = []
    for key, exp_val in expected.items():
        act_val = actual.get(key)
        if act_val is None or not math.isclose(float(exp_val), float(act_val), abs_tol=tol):
            violations.append(f"{key}: expected {exp_val}, got {act_val}")
    return violations


def run_phase1h_suite(cases_path: Path = DEFAULT_PHASE1H_CASES) -> dict[str, Any]:
    """Evaluate all synthetic Phase 1H quality cases offline and return structured report."""
    payload = json.loads(cases_path.read_text(encoding="utf-8"))
    cases = payload.get("cases", [])
    case_results: list[dict[str, Any]] = []
    total_violations = 0

    for case in cases:
        doc_type = DocType(case["doc_type"])
        profile = BusinessProfile(case.get("business_profile", "udyam_micro"))

        if doc_type == DocType.SHOP_LEASE:
            ext = LeaseExtraction.model_validate(case["extraction"])
            findings, cashflow = evaluate_lease(ext, profile)
            cb = cashflow.breakdown
            actual_numeric: dict[str, Optional[float]] = {
                "printed_monthly_cost": cb.printed_monthly_cost,
                "effective_base_amount": cb.effective_base_amount,
                "true_monthly_cost": cb.true_monthly_cost,
                "monthly_cash_outflow": cb.monthly_cash_outflow,
                "effective_deposit_amount": cb.effective_deposit_amount,
                "deposit_opportunity_cost_monthly": cb.deposit_opportunity_cost_monthly,
            }
        else:
            ext = SupplierQuoteExtraction.model_validate(case["extraction"])
            findings, cb = evaluate_supplier_quote(ext, profile)
            actual_numeric = {
                "printed_monthly_cost": cb.printed_monthly_cost,
                "effective_base_amount": cb.effective_base_amount,
                "true_monthly_cost": cb.true_monthly_cost,
            }

        confidences = build_field_confidences(ext)
        by_id = {f.id: f for f in findings}
        found_ids = set(by_id.keys())
        violations: list[str] = []

        violations.extend(check_numeric_expectations(case.get("expected_numeric", {}), actual_numeric))
        violations.extend(check_missing_clause_evidence(findings, case.get("expected_unanchored_ids", ())))
        violations.extend(check_kannada_localization(findings))
        violations.extend(check_localization_parity(findings))
        violations.extend(check_confidence_invariants(confidences))

        for exp_id in case.get("expected_finding_ids", []):
            if exp_id not in found_ids:
                violations.append(f"missing expected finding id: {exp_id}")

        for absent_id in case.get("expected_absent_finding_ids", []):
            if absent_id in found_ids:
                violations.append(f"unexpected finding id present: {absent_id}")

        min_iou = float(case.get("expected_min_iou", 0.5))
        bbox_ious: dict[str, float] = {}
        for fid, expected_box in case.get("expected_bboxes", {}).items():
            finding = by_id.get(fid)
            if finding is None or finding.bbox is None:
                violations.append(f"{fid}: expected bbox missing")
                continue
            iou = compute_bbox_iou(expected_box, finding.bbox)
            bbox_ious[fid] = iou
            if iou < min_iou:
                violations.append(f"{fid}: bbox IoU {iou} < {min_iou}")

        conf_by_name = {fc.field_name: fc for fc in confidences}
        for review_field in case.get("expected_needs_review_fields", []):
            fc = conf_by_name.get(review_field)
            if fc is None or not fc.needs_review:
                violations.append(f"{review_field}: expected needs_review=True")

        total_violations += len(violations)
        case_results.append(
            {
                "case_id": case["case_id"],
                "category": case["category"],
                "synthetic": bool(case.get("synthetic", True)),
                "passed": len(violations) == 0,
                "finding_ids": sorted(found_ids),
                "bbox_ious": bbox_ious,
                "violations": violations,
            }
        )

    return {
        "schema_version": payload.get("schema_version", "1.0-phase1h"),
        "mode": "synthetic_deterministic_offline",
        "is_live_llm_benchmark": False,
        "is_synthetic": True,
        "case_count": len(case_results),
        "passed_count": sum(1 for r in case_results if r["passed"]),
        "total_violations": total_violations,
        "cases": case_results,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    _ = argv
    results = run_phase1h_suite(DEFAULT_PHASE1H_CASES)
    DEFAULT_PHASE1H_OUTPUT.write_text(
        json.dumps(results, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(
        f"Phase 1H Synthetic Quality Suite: {results['passed_count']}/{results['case_count']} "
        f"passed (violations={results['total_violations']}, is_live_llm_benchmark=false)"
    )
    return 0 if results["total_violations"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
