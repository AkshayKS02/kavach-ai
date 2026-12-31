"""Offline tests for Phase 1H evaluation quality checks (M-4)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

from app.schemas import ConfidenceLevel, FieldConfidence, Finding, FindingCategory

_EVAL_DIR = Path(__file__).resolve().parent
_QC_PATH = _EVAL_DIR / "quality_checks.py"
_CASES_PATH = _EVAL_DIR / "synthetic_phase1h_cases.json"


def _load_qc():
    spec = importlib.util.spec_from_file_location("kavach_phase1h_qc", _QC_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["kavach_phase1h_qc"] = module
    spec.loader.exec_module(module)
    return module


def test_phase1h_synthetic_suite_passes_all_cases() -> None:
    qc = _load_qc()
    results = qc.run_phase1h_suite(_CASES_PATH)
    assert results["is_synthetic"] is True
    assert results["is_live_llm_benchmark"] is False
    assert results["case_count"] == 11
    assert results["passed_count"] == 11, results["cases"]
    assert results["total_violations"] == 0


def test_bbox_iou_and_validity() -> None:
    qc = _load_qc()
    assert qc.is_valid_bbox([100, 100, 200, 300]) is True
    assert qc.is_valid_bbox([200, 100, 100, 300]) is False
    assert qc.is_valid_bbox([0, 0, 1001, 50]) is False
    assert qc.compute_bbox_iou([0, 0, 100, 100], [0, 0, 100, 100]) == 1.0
    assert qc.compute_bbox_iou([0, 0, 100, 100], [200, 200, 300, 300]) == 0.0
    assert 0.3 < qc.compute_bbox_iou([0, 0, 100, 100], [50, 0, 150, 100]) < 0.35


def test_kannada_leak_detector_catches_internal_tokens() -> None:
    qc = _load_qc()
    bad = Finding(
        id="leak-test",
        category=FindingCategory.NEGOTIATE,
        is_omission=False,
        title_en="Override",
        title_kn="base_monthly_rent ತಿದ್ದುಪಡಿ",
        summary_en="Summary",
        summary_kn="pure_trader ವರ್ಗ",
        explanation_en="Explanation",
        explanation_kn="ವಿವರಣೆ",
        counter_offer_en="Offer",
        counter_offer_kn="ಪ್ರಸ್ತಾಪ",
    )
    violations = qc.check_kannada_localization([bad])
    assert any("base_monthly_rent" in v for v in violations)
    assert any("pure_trader" in v for v in violations)


def test_missing_clause_fallback_detector() -> None:
    qc = _load_qc()
    bad = Finding(
        id="lease-missing-repair-split",
        category=FindingCategory.MISSING_CLAUSE,
        is_omission=True,
        title_en="No repair split",
        title_kn="ದುರಸ್ತಿ ಹಂಚಿಕೆ ಇಲ್ಲ",
        summary_en="s",
        summary_kn="ಸ",
        explanation_en="e",
        explanation_kn="ವಿ",
        page_number=2,
        verbatim_quote="CAM Rs 3500",
        bbox=[100, 100, 200, 500],
        counter_offer_en="c",
        counter_offer_kn="ಪ",
    )
    violations = qc.check_missing_clause_evidence([bad], ["lease-missing-repair-split"])
    assert len(violations) == 1
    assert "unanchored" in violations[0]


def test_confidence_invariant_checker_catches_violations() -> None:
    qc = _load_qc()
    bad_confs = [
        FieldConfidence(
            field_name="gst_rate",
            label_en="GST rate",
            label_kn="GST ದರ",
            level=ConfidenceLevel.HIGH,
            source="not_found",
            value_present=False,
            needs_review=False,
        ),
        FieldConfidence(
            field_name="base_monthly_rent",
            label_en="Base rent",
            label_kn="ಮೂಲ ಬಾಡಿಗೆ",
            level=ConfidenceLevel.HIGH,
            source="handwritten",
            value_present=True,
            needs_review=False,
        ),
    ]
    violations = qc.check_confidence_invariants(bad_confs)
    assert len(violations) == 3
