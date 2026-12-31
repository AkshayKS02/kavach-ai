"""Comprehensive offline tests for Kavach Phase 1H (M-1, M-3, M-5, persistence)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
import uuid

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.db import (
    LocalScanStore,
    PreparedBlob,
    _decode_cost_breakdown_envelope,
    _encode_cost_breakdown_envelope,
)
from app.extractor import (
    _GeminiLeasePayload,
    _GeminiQuotePayload,
    _LEASE_PROMPT,
    _convert_lease_payload,
)
from app.main import create_app
from app.rules.cashflow import calculate_lease_cashflow, calculate_quote_cashflow
from app.rules.confidence import build_field_confidences
from app.rules.lease_rules import evaluate_lease
from app.rules.models import (
    CounterpartyRole,
    EnterpriseActivity,
    EnterpriseTier,
    EvidenceSpan,
    GstTreatment,
    LeaseExtraction,
    LockInScope,
    RawFieldConfidence,
    SupplierQuoteExtraction,
)
from app.schemas import (
    BusinessProfile,
    ConfidenceLevel,
    CostBreakdown,
    DocType,
    FindingCategory,
    ScanReport,
)


# ---------------------------------------------------------------------------
# M-1 — Cost Transparency & Override Math (zero double-counting)
# ---------------------------------------------------------------------------
def test_m1_lease_deposit_assumption_and_cash_outflow_disclosure() -> None:
    lease = LeaseExtraction(
        base_monthly_rent=25000,
        cam_monthly=3500,
        security_deposit=250000,
        gst_treatment=GstTreatment.INCLUSIVE,
    )
    cf = calculate_lease_cashflow(lease, annual_opportunity_cost_rate=0.12)
    cb = cf.breakdown

    assert cb.printed_base_amount == 25000
    assert cb.effective_base_amount == 25000
    assert cb.monthly_cash_outflow == 28500
    assert cb.effective_deposit_amount == 250000
    assert cb.deposit_opportunity_cost_monthly == 2500
    assert cb.deposit_opportunity_cost_annual_rate == 0.12
    assert cb.true_monthly_cost == 31000
    assert cb.monthly_cash_outflow + cb.deposit_opportunity_cost_monthly == cb.true_monthly_cost

    # Verify adjustments sum cleanly to true_monthly_cost - printed_monthly_cost
    included_sum = sum(a.delta for a in cb.adjustments if a.included_in_total)
    assert cb.printed_monthly_cost + included_sum == cb.true_monthly_cost

    assumed = next(a for a in cb.adjustments if a.kind == "assumed_financing")
    assert assumed.is_assumed is True
    assert "12%" in (assumed.basis_en or "")
    assert "not a cash payment" in (assumed.basis_en or "").lower()
    assert "12%" in (assumed.basis_kn or "")


def test_m1_lease_negative_and_positive_overrides_without_double_counting() -> None:
    lease = LeaseExtraction(
        base_monthly_rent=25000,
        cam_monthly=4000,
        security_deposit=300000,
        gst_treatment=GstTreatment.INCLUSIVE,
        handwritten_overrides={
            "base_monthly_rent": 22000,  # -3000
            "cam_monthly": 2500,         # -1500
            "security_deposit": 200000,  # -100000 principal (opp cost 2000/mo)
        },
    )
    findings, cf = evaluate_lease(lease, BusinessProfile.UDYAM_MICRO)
    cb = cf.breakdown

    assert cf.handwritten_rent_delta == -3000
    assert cf.cam_override_delta == -1500
    assert cf.deposit_override_delta == -100000
    assert cb.monthly_cash_outflow == 22000 + 2500
    assert cb.deposit_opportunity_cost_monthly == 2000
    assert cb.true_monthly_cost == 22000 + 2500 + 2000

    # Zero double-counting: printed + sum(included_in_total deltas) == true_monthly_cost
    assert cb.printed_monthly_cost + sum(a.delta for a in cb.adjustments if a.included_in_total) == cb.true_monthly_cost

    cam_override_adj = next(a for a in cb.adjustments if a.field == "cam_monthly" and a.kind == "override")
    assert cam_override_adj.delta == -1500
    assert cam_override_adj.included_in_total is False

    dep_override_adj = next(a for a in cb.adjustments if a.field == "security_deposit" and a.kind == "principal_override")
    assert dep_override_adj.delta == -100000
    assert dep_override_adj.included_in_total is False

    hw_finding = next(f for f in findings if f.id == "lease-handwritten-override")
    assert "3,000" in hw_finding.explanation_en
    assert "1,500" in hw_finding.explanation_en
    assert "1,00,000" in hw_finding.explanation_en


def test_m1_quote_freight_and_base_override_deltas_without_double_counting() -> None:
    quote = SupplierQuoteExtraction(
        quoted_amount=50000,
        freight_or_packing_fee=3000,
        gst_treatment=GstTreatment.EXCLUSIVE,
        gst_rate=0.18,
        handwritten_overrides={
            "quoted_amount": 45000,           # -5000
            "freight_or_packing_fee": 1000,   # -2000
        },
        user_role=CounterpartyRole.BUYER,
        supplier_udyam_registered=True,
        supplier_enterprise_tier=EnterpriseTier.MICRO,
        supplier_activity_type=EnterpriseActivity.MANUFACTURER,
    )
    qcf = calculate_quote_cashflow(quote)
    cb = qcf.breakdown

    assert qcf.handwritten_base_delta == -5000
    assert qcf.freight_override_delta == -2000
    assert qcf.gst_amount == round((45000 + 1000) * 0.18)
    assert cb.true_monthly_cost == 45000 + 1000 + 8280
    assert cb.printed_monthly_cost + sum(a.delta for a in cb.adjustments if a.included_in_total) == cb.true_monthly_cost

    fr_override_adj = next(a for a in cb.adjustments if a.field == "freight_or_packing_fee" and a.kind == "override")
    assert fr_override_adj.delta == -2000
    assert fr_override_adj.included_in_total is False


# ---------------------------------------------------------------------------
# M-3 — Lease Lock-In Extraction & Deterministic Rules
# ---------------------------------------------------------------------------
def test_m3_lock_in_schema_and_prompt_distinguish_from_lease_term() -> None:
    from google.genai import _transformers as t

    lease_schema = t.t_schema(None, _GeminiLeasePayload)
    assert "lock_in_months" in lease_schema.properties
    assert "lock_in_scope" in lease_schema.properties
    assert "field_confidences" in lease_schema.properties

    quote_schema = t.t_schema(None, _GeminiQuotePayload)
    assert "field_confidences" in quote_schema.properties

    lower = _LEASE_PROMPT.lower()
    assert "lock-in" in lower
    assert "lease_term_months" in lower
    assert "never infer" in lower
    assert "lock_in_is_ambiguous" in lower


def test_m3_missing_lock_in_never_inferred_from_lease_term() -> None:
    payload = _GeminiLeasePayload(
        title="No Lock-In Lease",
        base_monthly_rent=25000,
        lease_term_months=11,
    )
    res = _convert_lease_payload(payload, max_page=2)
    assert isinstance(res.data, LeaseExtraction)
    assert res.data.lease_term_months == 11
    assert res.data.lock_in_months is None
    assert res.data.lock_in_scope == LockInScope.UNKNOWN
    assert res.data.lock_in_is_ambiguous is None

    findings, _ = evaluate_lease(res.data, BusinessProfile.UDYAM_MICRO)
    assert not any("lock-in" in f.id for f in findings)


@pytest.mark.parametrize(
    "updates,expected_id,expected_cat,expected_review",
    [
        (
            {"lock_in_months": 6, "lock_in_scope": LockInScope.TENANT_ONLY},
            "lease-lock-in-one-sided",
            FindingCategory.WALK_AWAY_TRAP,
            False,
        ),
        (
            {"lock_in_months": 6, "lock_in_scope": LockInScope.MUTUAL},
            "lease-long-lock-in",
            FindingCategory.NEGOTIATE,
            False,
        ),
        (
            {"lock_in_months": 3, "lock_in_scope": LockInScope.MUTUAL},
            "lease-lock-in-period",
            FindingCategory.NEGOTIATE,
            False,
        ),
        (
            {"lock_in_months": 12, "lock_in_scope": LockInScope.MUTUAL, "lease_term_months": 11},
            "lease-lock-in-exceeds-term",
            FindingCategory.WALK_AWAY_TRAP,
            True,
        ),
        (
            {"lock_in_months": None, "lock_in_scope": LockInScope.UNKNOWN, "lock_in_is_ambiguous": True},
            "lease-ambiguous-lock-in",
            FindingCategory.NEGOTIATE,
            True,
        ),
        (
            {"lock_in_months": 4, "lock_in_scope": LockInScope.LANDLORD_ONLY},
            "lease-lock-in-landlord-only",
            FindingCategory.NEGOTIATE,
            True,
        ),
    ],
)
def test_m3_lock_in_rule_matrix(updates, expected_id, expected_cat, expected_review) -> None:
    base = LeaseExtraction(
        base_monthly_rent=25000,
        cam_monthly=0,
        security_deposit=100000,
        annual_escalation_pct=5,
        eviction_notice_days=30,
        deposit_refund_days=15,
        gst_treatment=GstTreatment.INCLUSIVE,
        has_bescom_submeter_terms=True,
        has_repair_split_terms=True,
        evidence={
            "rent": EvidenceSpan(page_number=1, verbatim_quote="Rent 25000", bbox=[100, 100, 150, 500]),
            "lock_in": EvidenceSpan(page_number=2, verbatim_quote="Lock-in clause", bbox=[500, 80, 580, 900]),
        },
        **updates,
    )
    findings, _ = evaluate_lease(base, BusinessProfile.UDYAM_MICRO)
    matched = next(f for f in findings if f.id == expected_id)
    assert matched.category == expected_cat
    assert matched.needs_human_review is expected_review
    assert matched.page_number == 2
    assert matched.bbox == [500, 80, 580, 900]
    assert matched.title_en and matched.title_kn
    assert matched.explanation_en and matched.explanation_kn


def test_m3_lock_in_does_not_fall_back_to_eviction_or_rent_evidence() -> None:
    lease = LeaseExtraction(
        base_monthly_rent=25000,
        lock_in_months=None,
        lock_in_is_ambiguous=True,
        evidence={
            "rent": EvidenceSpan(page_number=1, verbatim_quote="Rent 25000", bbox=[100, 100, 150, 500]),
            "eviction": EvidenceSpan(page_number=2, verbatim_quote="30 days notice", bbox=[400, 100, 460, 500]),
        },
    )
    findings, _ = evaluate_lease(lease, BusinessProfile.UDYAM_MICRO)
    li = next(f for f in findings if f.id == "lease-ambiguous-lock-in")
    assert li.page_number is None
    assert li.verbatim_quote is None
    assert li.bbox is None


# ---------------------------------------------------------------------------
# M-5 — Per-Field Confidence Normalization & Persistence Compatibility
# ---------------------------------------------------------------------------
def test_m5_confidence_invariants_enforced_deterministically() -> None:
    lease = LeaseExtraction(
        base_monthly_rent=25000,
        cam_monthly=3000,
        security_deposit=100000,
        deposit_refund_days=None,  # Missing — model tries to lie HIGH!
        lock_in_months=None,
        lock_in_is_ambiguous=True,
        handwritten_overrides={"base_monthly_rent": 28000},
        field_confidences={
            "base_monthly_rent": RawFieldConfidence(level=ConfidenceLevel.HIGH),
            "deposit_refund_days": RawFieldConfidence(level=ConfidenceLevel.HIGH),
            "cam_monthly": RawFieldConfidence(level=ConfidenceLevel.LOW),
            # security_deposit intentionally omitted -> must default to MEDIUM (not HIGH)
        },
    )
    confs = {fc.field_name: fc for fc in build_field_confidences(lease)}

    # Handwritten capped at MEDIUM + needs_review=True
    assert confs["base_monthly_rent"].source == "handwritten"
    assert confs["base_monthly_rent"].level == ConfidenceLevel.MEDIUM
    assert confs["base_monthly_rent"].needs_review is True

    # Missing forced to MISSING even when model claimed HIGH
    assert confs["deposit_refund_days"].level == ConfidenceLevel.MISSING
    assert confs["deposit_refund_days"].value_present is False
    assert confs["deposit_refund_days"].source == "not_found"

    # Ambiguous lock-in forced unclear + needs_review=True
    assert confs["lock_in_months"].source == "unclear"
    assert confs["lock_in_months"].needs_review is True

    # Low numeric confidence forced needs_review=True
    assert confs["cam_monthly"].level == ConfidenceLevel.LOW
    assert confs["cam_monthly"].needs_review is True

    # Unreported present field defaults conservatively to MEDIUM
    assert confs["security_deposit"].level == ConfidenceLevel.MEDIUM


def test_m5_backward_compatibility_and_envelope_round_trip(tmp_path: Path) -> None:
    # 1. Legacy cost_breakdown JSON without Phase 1H fields or _field_confidences decodes cleanly.
    legacy_cb_json = {
        "printed_monthly_cost": 25000,
        "true_monthly_cost": 31000,
        "currency": "INR",
        "add_ons": [{"label": "+₹3,500 CAM", "amount": 3500}],
    }
    cb, fc_list = _decode_cost_breakdown_envelope(legacy_cb_json)
    assert cb.printed_monthly_cost == 25000
    assert cb.adjustments == []
    assert fc_list == []

    # 2. Envelope round-trip preserves field_confidences without polluting CostBreakdown.
    lease = LeaseExtraction(
        base_monthly_rent=25000,
        cam_monthly=3500,
        security_deposit=250000,
        handwritten_overrides={"base_monthly_rent": 28000},
    )
    findings, cf = evaluate_lease(lease, BusinessProfile.UDYAM_MICRO)
    confs = build_field_confidences(lease)
    report = ScanReport(
        id=str(uuid.uuid4()),
        device_id="dev-test-1h",
        title="Phase 1H Lease",
        doc_type=DocType.SHOP_LEASE,
        business_profile=BusinessProfile.UDYAM_MICRO,
        created_at=datetime.now(timezone.utc),
        audio_summary_text_en="summary",
        audio_summary_text_kn="ಸಾರಾಂಶ",
        cost_breakdown=cf.breakdown,
        findings=findings,
        field_confidences=confs,
    )
    encoded = _encode_cost_breakdown_envelope(report)
    assert "_field_confidences" in encoded
    decoded_cb, decoded_fc = _decode_cost_breakdown_envelope(encoded)
    assert decoded_cb.true_monthly_cost == cf.breakdown.true_monthly_cost
    assert len(decoded_fc) == len(confs)

    # 3. LocalScanStore round-trip + API response contract returns field_confidences cleanly.
    store = LocalScanStore(
        db_path=tmp_path / "scans.db",
        storage_dir=tmp_path / "storage",
        media_signing_secret="test-secret-0123456789abcdef0123456789",
    )
    store.save_scan(
        report=report,
        image_blobs=[PreparedBlob(data=b"\xff\xd8\xff\xe0", content_type="image/jpeg", extension="jpg")],
        summary_audio=None,
        finding_audios={},
    )
    loaded = store.get_scan(report.id, "dev-test-1h")
    assert loaded is not None
    assert len(loaded.field_confidences) == len(confs)
    assert loaded.cost_breakdown.monthly_cash_outflow == 31500
    # Verify CostBreakdown wire model has zero private envelope leakage
    assert "_field_confidences" not in loaded.cost_breakdown.model_dump()


def test_m5_api_scan_returns_transparency_and_confidence(tmp_path: Path) -> None:
    cfg = Settings(
        mock_ai=True,
        auth_require_device_token=True,
        allow_legacy_device_id=False,
        device_token_pepper="p" * 40,
        local_db_path=tmp_path / "api.db",
        local_storage_dir=tmp_path / "api_storage",
    )
    app = create_app(settings=cfg)
    client = TestClient(app)

    reg = client.post("/api/devices/register")
    assert reg.status_code == 201
    token = reg.json()["device_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Tiny valid JPEG via OpenCV
    import cv2
    import numpy as np

    img = np.full((240, 240, 3), 240, dtype=np.uint8)
    cv2.putText(img, "RENT 25000", (20, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 2)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok

    scan_res = client.post(
        "/api/scan",
        headers=headers,
        data={"doc_type": "shop_lease", "business_profile": "udyam_micro", "language": "kn"},
        files=[("files[]", ("page1.jpg", buf.tobytes(), "image/jpeg"))],
    )
    assert scan_res.status_code == 200
    body = scan_res.json()
    assert "field_confidences" in body and len(body["field_confidences"]) > 0
    assert body["cost_breakdown"]["deposit_opportunity_cost_annual_rate"] == 0.12
    assert body["cost_breakdown"]["monthly_cash_outflow"] is not None
    assert len(body["cost_breakdown"]["adjustments"]) > 0
    assert "_field_confidences" not in body["cost_breakdown"]

    get_res = client.get(f"/api/scans/{body['id']}", headers=headers)
    assert get_res.status_code == 200
    fetched = get_res.json()
    assert fetched["field_confidences"] == body["field_confidences"]
    assert fetched["cost_breakdown"]["monthly_cash_outflow"] == body["cost_breakdown"]["monthly_cash_outflow"]
