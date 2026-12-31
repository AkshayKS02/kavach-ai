"""Offline unit tests for schemas, cash-flow calculator, lease rules, and quote rules."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.rules.cashflow import (
    calculate_lease_cashflow,
    calculate_quote_cashflow,
    calculate_quote_cost_breakdown,
)
from app.rules.formatting import format_inr
from app.rules.lease_rules import evaluate_lease
from app.rules.models import (
    CounterpartyRole,
    EnterpriseActivity,
    EnterpriseTier,
    EvidenceSpan,
    GstTreatment,
    LeaseExtraction,
    PaymentTrigger,
    SupplierQuoteExtraction,
)
from app.rules.quote_rules import evaluate_supplier_quote
from app.schemas import (
    BusinessProfile,
    DocType,
    Finding,
    FindingCategory,
    ScanReport,
    ScanSummary,
    StatusBadge,
)


# ---------------------------------------------------------------------------
# Schema & Formatting Tests
# ---------------------------------------------------------------------------
def test_format_inr_indian_grouping() -> None:
    assert format_inr(0) == "0"
    assert format_inr(950) == "950"
    assert format_inr(1000) == "1,000"
    assert format_inr(25000) == "25,000"
    assert format_inr(250000) == "2,50,000"
    assert format_inr(12345678) == "1,23,45,678"
    assert format_inr(31450.5) == "31,450.50"
    assert format_inr(-250000) == "-2,50,000"


def test_locked_scan_report_and_summary_round_trip() -> None:
    payload = {
        "id": "550e8400-e29b-41d4-a716-446655440000",
        "device_id": "device-123",
        "title": "Jayanagar Bakery Shop Lease",
        "doc_type": "shop_lease",
        "business_profile": "udyam_micro",
        "created_at": "2026-12-26T16:00:00Z",
        "image_urls": ["https://example.com/page-1.jpg"],
        "audio_summary_url": "https://example.com/summary.wav",
        "audio_summary_text_en": "2 walk-away traps found.",
        "audio_summary_text_kn": "2 ಗಂಭೀರ ಅಪಾಯಗಳು ಪತ್ತೆಯಾಗಿವೆ.",
        "cost_breakdown": {
            "printed_monthly_cost": 25000,
            "true_monthly_cost": 31450,
            "currency": "INR",
            "add_ons": [
                {"label": "+₹3,500 CAM", "amount": 3500},
                {"label": "+₹2,950 locked deposit cost", "amount": 2950},
            ],
        },
        "findings": [
            {
                "id": "finding-1",
                "category": "walk_away_trap",
                "is_omission": False,
                "title_en": "Unilateral Deposit Forfeiture",
                "title_kn": "ಏಕಪಕ್ಷೀಯ ಠೇವಣಿ ಕಡಿತ",
                "summary_en": "Landlord can deduct arbitrary painting & repair charges.",
                "summary_kn": "ಮಾಲೀಕರು ಮನಬಂದಂತೆ ಬಣ್ಣ ಮತ್ತು ದುರಸ್ತಿ ವೆಚ್ಚ ಕಡಿತಗೊಳಿಸಬಹುದು.",
                "explanation_en": "Plain explanation.",
                "explanation_kn": "ಸರಳ ವಿವರಣೆ.",
                "page_number": 1,
                "verbatim_quote": "6. Security Deposit: ...",
                "bbox": [310, 120, 420, 880],
                "statutory_ref": None,
                "counter_offer_en": "Sir, I am ready to sign...",
                "counter_offer_kn": "ಸರ್, ನಾನು ಒಪ್ಪಂದಕ್ಕೆ ಸಹಿ ಹಾಕಲು ಸಿದ್ಧನಿದ್ದೇನೆ...",
                "audio_url": "https://example.com/f1.wav",
            }
        ],
    }
    report = ScanReport.model_validate(payload)
    assert report.doc_type == DocType.SHOP_LEASE
    assert report.business_profile == BusinessProfile.UDYAM_MICRO
    assert report.findings[0].bbox == [310, 120, 420, 880]
    assert report.findings[0].is_handwritten_override is False
    assert report.findings[0].needs_human_review is False

    summary = ScanSummary.from_report(report)
    assert summary.walk_away_count == 1
    assert summary.missing_count == 0
    assert summary.true_monthly_cost == 31450
    assert summary.status_badge == StatusBadge.CRITICAL


@pytest.mark.parametrize(
    "bad_bbox",
    [
        [100, 100, 200],  # wrong length
        [-1, 100, 200, 300],  # below 0
        [100, 100, 1001, 300],  # above 1000
        [300, 100, 200, 400],  # y_min > y_max
        [100, 400, 200, 400],  # x_min == x_max
        [100.5, 100, 200, 400],  # non-integer float
        [True, 100, 200, 400],  # boolean rejected
    ],
)
def test_finding_bbox_validation_rejects_invalid_boxes(bad_bbox) -> None:
    with pytest.raises(ValidationError):
        Finding(
            id="bad",
            category=FindingCategory.WALK_AWAY_TRAP,
            is_omission=False,
            title_en="t",
            title_kn="ಕ",
            summary_en="s",
            summary_kn="ಸ",
            explanation_en="e",
            explanation_kn="ವಿ",
            bbox=bad_bbox,
            counter_offer_en="c",
            counter_offer_kn="ಪ",
        )


def test_finding_allows_null_bbox_for_omissions() -> None:
    finding = Finding(
        id="omission",
        category=FindingCategory.MISSING_CLAUSE,
        is_omission=True,
        title_en="Missing clause",
        title_kn="ಷರತ್ತು ಇಲ್ಲ",
        summary_en="Silent.",
        summary_kn="ತಿಳಿಸಿಲ್ಲ.",
        explanation_en="Explanation.",
        explanation_kn="ವಿವರಣೆ.",
        page_number=None,
        verbatim_quote=None,
        bbox=None,
        counter_offer_en="Offer.",
        counter_offer_kn="ಪ್ರಸ್ತಾಪ.",
    )
    assert finding.bbox is None
    assert finding.page_number is None


# ---------------------------------------------------------------------------
# Cash-Flow Calculator Tests
# ---------------------------------------------------------------------------
def test_lease_cashflow_standard_and_reconciliation() -> None:
    lease = LeaseExtraction(
        base_monthly_rent=25000,
        cam_monthly=3500,
        security_deposit=250000,
        gst_treatment=GstTreatment.INCLUSIVE,
    )
    res = calculate_lease_cashflow(lease, annual_opportunity_cost_rate=0.12)

    assert res.breakdown.printed_monthly_cost == 25000
    assert res.deposit_opportunity_cost_monthly == 2500
    assert res.gst_amount_monthly == 0
    assert res.potential_gst_exposure_monthly is None
    assert res.breakdown.true_monthly_cost == 31000
    assert (
        res.breakdown.printed_monthly_cost + sum(a.amount for a in res.breakdown.add_ons)
        == res.breakdown.true_monthly_cost
    )
    assert res.effective_total_over_term == 31000 * 11
    assert any("2,500" in a.label for a in res.breakdown.add_ons)


def test_lease_cashflow_exclusive_gst_and_custom_rate() -> None:
    lease = LeaseExtraction(
        base_monthly_rent=20000,
        cam_monthly=0,
        security_deposit=120000,
        gst_treatment=GstTreatment.EXCLUSIVE,
        gst_rate=None,  # triggers explicit assumption note at 18%
    )
    res = calculate_lease_cashflow(lease, annual_opportunity_cost_rate=0.15)
    assert res.gst_amount_monthly == 3600
    assert res.deposit_opportunity_cost_monthly == 1500
    assert res.breakdown.true_monthly_cost == 25100
    assert any("18%" in note for note in res.unknowns)


def test_lease_cashflow_does_not_silently_add_unspecified_gst() -> None:
    lease = LeaseExtraction(
        base_monthly_rent=25000,
        cam_monthly=0,
        security_deposit=0,
        gst_treatment=GstTreatment.UNSPECIFIED,
    )
    res = calculate_lease_cashflow(lease)
    assert res.gst_amount_monthly == 0
    assert res.breakdown.true_monthly_cost == 25000
    assert res.potential_gst_exposure_monthly == 4500
    assert any("unspecified" in u.lower() for u in res.unknowns)


def test_lease_cashflow_applies_handwritten_overrides() -> None:
    lease = LeaseExtraction(
        base_monthly_rent=25000,
        cam_monthly=2000,
        security_deposit=200000,
        gst_treatment=GstTreatment.EXEMPT,
        handwritten_overrides={"base_monthly_rent": 28000, "security_deposit": 300000},
    )
    res = calculate_lease_cashflow(lease)
    assert res.printed_base_rent == 25000
    assert res.effective_base_rent == 28000
    assert res.handwritten_rent_delta == 3000
    assert res.effective_security_deposit == 300000
    assert res.deposit_opportunity_cost_monthly == 3000
    assert res.breakdown.printed_monthly_cost == 25000
    assert res.breakdown.true_monthly_cost == 33000
    assert (
        res.breakdown.printed_monthly_cost + sum(a.amount for a in res.breakdown.add_ons)
        == res.breakdown.true_monthly_cost
    )
    assert any("handwritten rent override" in a.label for a in res.breakdown.add_ons)
    assert set(res.applied_handwritten_overrides) == {"base_monthly_rent", "security_deposit"}


def test_lease_cashflow_rejects_invalid_inputs() -> None:
    lease = LeaseExtraction(base_monthly_rent=10000)
    with pytest.raises(ValueError):
        calculate_lease_cashflow(lease, annual_opportunity_cost_rate=1.5)
    with pytest.raises(ValueError):
        calculate_lease_cashflow(lease, annual_opportunity_cost_rate=-0.1)
    with pytest.raises(ValueError):
        calculate_lease_cashflow(lease, lease_months=0)
    with pytest.raises(ValidationError):
        LeaseExtraction(base_monthly_rent=-100)
    with pytest.raises(ValidationError):
        LeaseExtraction(base_monthly_rent=float("nan"))


def test_quote_cost_breakdown_respects_gst_treatment() -> None:
    unspecified = SupplierQuoteExtraction(
        quoted_amount=50000,
        freight_or_packing_fee=2000,
        gst_treatment=GstTreatment.UNSPECIFIED,
    )
    cb_unspec = calculate_quote_cost_breakdown(unspecified)
    assert cb_unspec.printed_monthly_cost == 50000
    assert cb_unspec.true_monthly_cost == 52000  # GST NOT silently added

    exclusive = SupplierQuoteExtraction(
        quoted_amount=50000,
        freight_or_packing_fee=2000,
        gst_treatment=GstTreatment.EXCLUSIVE,
        gst_rate=0.18,
    )
    cb_excl = calculate_quote_cost_breakdown(exclusive)
    assert cb_excl.true_monthly_cost == 50000 + 2000 + 9360


# ---------------------------------------------------------------------------
# Lease Rule Engine Tests
# ---------------------------------------------------------------------------
def _compliant_lease() -> LeaseExtraction:
    return LeaseExtraction(
        base_monthly_rent=25000,
        cam_monthly=2000,
        security_deposit=150000,
        annual_escalation_pct=5.0,
        eviction_notice_days=30,
        deposit_refund_days=15,
        gst_treatment=GstTreatment.INCLUSIVE,
        unilateral_deposit_forfeiture=False,
        arbitrary_eviction_without_cause=False,
        uncapped_maintenance_pass_through=False,
        has_bescom_submeter_terms=True,
        has_repair_split_terms=True,
    )


def test_compliant_lease_produces_no_findings() -> None:
    findings, cashflow = evaluate_lease(_compliant_lease(), BusinessProfile.UDYAM_MICRO)
    assert findings == []
    assert cashflow.breakdown.true_monthly_cost == 25000 + 2000 + 1500


def test_lease_all_traps_and_omissions_detected() -> None:
    risky = LeaseExtraction(
        base_monthly_rent=25000,
        cam_monthly=3500,
        security_deposit=250000,
        annual_escalation_pct=15.0,
        eviction_notice_days=15,
        deposit_refund_days=None,
        gst_treatment=GstTreatment.UNSPECIFIED,
        unilateral_deposit_forfeiture=True,
        uncapped_maintenance_pass_through=True,
        has_bescom_submeter_terms=False,
        has_repair_split_terms=None,
        handwritten_overrides={"base_monthly_rent": 27000},
        evidence={
            "deposit": EvidenceSpan(
                page_number=2,
                verbatim_quote="6. Security Deposit: Rs. 2,50,000/-",
                bbox=[310, 120, 420, 880],
            ),
            "rent": EvidenceSpan(
                page_number=1,
                verbatim_quote="Rent Rs. 27,000/- (handwritten)",
                bbox=[150, 100, 210, 700],
                is_handwritten_override=True,
            ),
        },
    )
    findings, _ = evaluate_lease(risky, BusinessProfile.UDYAM_MICRO)
    ids = {f.id for f in findings}

    assert {
        "lease-unilateral-forfeiture",
        "lease-high-escalation",
        "lease-arbitrary-eviction",
        "lease-uncapped-maintenance",
        "lease-missing-deposit-refund-timeline",
        "lease-missing-bescom-submeter",
        "lease-unspecified-gst",
        "lease-missing-repair-split",
        "lease-handwritten-override",
    } == ids

    for f in findings:
        assert f.title_en and f.title_kn
        assert f.explanation_en and f.explanation_kn
        assert f.counter_offer_en and f.counter_offer_kn
        assert f.audio_url is None

    refund = next(f for f in findings if f.id == "lease-missing-deposit-refund-timeline")
    assert refund.category == FindingCategory.MISSING_CLAUSE
    assert refund.is_omission is True
    assert refund.page_number is None
    assert refund.verbatim_quote is None
    assert refund.bbox is None

    hw = next(f for f in findings if f.id == "lease-handwritten-override")
    assert hw.category == FindingCategory.NEGOTIATE
    assert hw.is_handwritten_override is True


def test_lease_boundary_escalation_and_eviction_notice() -> None:
    boundary = _compliant_lease().model_copy(
        update={"annual_escalation_pct": 10.0, "eviction_notice_days": 30}
    )
    findings, _ = evaluate_lease(boundary, BusinessProfile.UDYAM_SMALL)
    assert all(f.category != FindingCategory.WALK_AWAY_TRAP for f in findings)
    assert any(f.id == "lease-moderate-escalation" and f.category == FindingCategory.NEGOTIATE for f in findings)

    over = _compliant_lease().model_copy(
        update={"annual_escalation_pct": 10.1, "eviction_notice_days": 29}
    )
    over_findings, _ = evaluate_lease(over, BusinessProfile.UDYAM_SMALL)
    over_ids = {f.id for f in over_findings}
    assert "lease-high-escalation" in over_ids
    assert "lease-arbitrary-eviction" in over_ids


# ---------------------------------------------------------------------------
# Supplier Quote Rule Engine Tests
# ---------------------------------------------------------------------------
def _clean_quote(**overrides) -> SupplierQuoteExtraction:
    base = {
        "quoted_amount": 100000,
        "gst_treatment": GstTreatment.INCLUSIVE,
        "payment_days": 30,
        "has_written_agreement": True,
        "payment_trigger": PaymentTrigger.ACCEPTANCE,
        "advance_pct": 30,
        "is_advance_non_refundable": False,
        "delivery_sla_days": 14,
        "damaged_return_window_days": 7,
        "user_role": CounterpartyRole.BUYER,
        "supplier_udyam_registered": True,
        "supplier_enterprise_tier": EnterpriseTier.MICRO,
        "supplier_activity_type": EnterpriseActivity.MANUFACTURER,
    }
    base.update(overrides)
    return SupplierQuoteExtraction(**base)


@pytest.mark.parametrize(
    "buyer_profile",
    [
        BusinessProfile.UDYAM_MICRO,
        BusinessProfile.UDYAM_SMALL,
        BusinessProfile.UDYAM_MEDIUM,
        BusinessProfile.TRADER_UNREGISTERED,
    ],
)
def test_buyer_profile_alone_never_determines_supplier_eligibility(
    buyer_profile: BusinessProfile,
) -> None:
    # Ambiguous supplier metadata + Net 90 must ALWAYS require human/CA review,
    # regardless of which business_profile the buyer has selected.
    quote = _clean_quote(
        payment_days=90,
        supplier_udyam_registered=None,
        supplier_enterprise_tier=EnterpriseTier.UNKNOWN,
        supplier_activity_type=EnterpriseActivity.UNKNOWN,
    )
    findings, _ = evaluate_supplier_quote(quote, buyer_profile)
    net_finding = next(f for f in findings if "90" in f.title_en)
    assert net_finding.needs_human_review is True
    assert "NOT a definitive" in net_finding.explanation_en
    assert "CA" in net_finding.explanation_en


@pytest.mark.parametrize(
    "buyer_profile",
    [
        BusinessProfile.UDYAM_MEDIUM,
        BusinessProfile.TRADER_UNREGISTERED,
    ],
)
def test_confirmed_qualifying_supplier_flagged_even_when_buyer_is_medium_or_unregistered(
    buyer_profile: BusinessProfile,
) -> None:
    quote = _clean_quote(
        payment_days=90,
        payment_trigger=PaymentTrigger.INVOICE_DATE,
        supplier_udyam_registered=True,
        supplier_enterprise_tier=EnterpriseTier.SMALL,
        supplier_activity_type=EnterpriseActivity.MANUFACTURER,
    )
    findings, _ = evaluate_supplier_quote(quote, buyer_profile)
    f = next(item for item in findings if item.id == "quote-payment-over-45-days")
    assert f.category == FindingCategory.WALK_AWAY_TRAP
    assert f.needs_human_review is False
    assert "Sec 15" in (f.statutory_ref or "")
    assert "Sec 16/23" in (f.statutory_ref or "")
    assert "Sec 37(2)(g)" in (f.statutory_ref or "")
    assert "not legal or tax advice" in f.explanation_en.lower()
    assert "acceptance" in f.explanation_en.lower()
    assert "invoice date" in f.explanation_en.lower()


@pytest.mark.parametrize(
    "non_qualifying_updates",
    [
        {"supplier_enterprise_tier": EnterpriseTier.MEDIUM},
        {"supplier_enterprise_tier": EnterpriseTier.UNREGISTERED, "supplier_udyam_registered": False},
        {"supplier_activity_type": EnterpriseActivity.PURE_TRADER},
    ],
)
def test_non_qualifying_suppliers_do_not_get_msmed_deferral_flag(
    non_qualifying_updates: dict,
) -> None:
    quote = _clean_quote(payment_days=90, **non_qualifying_updates)
    findings, _ = evaluate_supplier_quote(quote, BusinessProfile.UDYAM_MICRO)
    f = next(item for item in findings if item.id == "quote-payment-long-commercial")
    assert f.category == FindingCategory.NEGOTIATE
    assert f.statutory_ref is None
    assert "do not apply" in f.explanation_en.lower()


def test_supplier_role_uses_own_profile_and_excludes_medium_and_unregistered() -> None:
    medium_supplier = _clean_quote(
        payment_days=90,
        user_role=CounterpartyRole.SUPPLIER,
        supplier_activity_type=EnterpriseActivity.MANUFACTURER,
    )
    findings_med, _ = evaluate_supplier_quote(medium_supplier, BusinessProfile.UDYAM_MEDIUM)
    assert any(f.id == "quote-payment-long-commercial" for f in findings_med)

    unreg_supplier = _clean_quote(
        payment_days=90,
        user_role=CounterpartyRole.SUPPLIER,
        supplier_activity_type=EnterpriseActivity.SERVICE_PROVIDER,
    )
    findings_unreg, _ = evaluate_supplier_quote(
        unreg_supplier, BusinessProfile.TRADER_UNREGISTERED
    )
    assert any(f.id == "quote-payment-long-commercial" for f in findings_unreg)


def test_sec15_written_vs_unwritten_agreement_timelines() -> None:
    # 30 days WITH written agreement -> compliant (<= 45 days)
    written_30 = _clean_quote(payment_days=30, has_written_agreement=True)
    assert evaluate_supplier_quote(written_30, BusinessProfile.UDYAM_MICRO)[0] == []

    # 30 days WITHOUT written agreement -> hits 15-day default!
    unwritten_30 = _clean_quote(payment_days=30, has_written_agreement=False)
    findings_u30, _ = evaluate_supplier_quote(unwritten_30, BusinessProfile.UDYAM_MICRO)
    u30 = next(f for f in findings_u30 if f.id == "quote-payment-unwritten-over-15-days")
    assert u30.category == FindingCategory.WALK_AWAY_TRAP
    assert "15-day" in u30.summary_en
    assert "15 days" in u30.explanation_en

    # 15 days WITHOUT written agreement -> compliant
    unwritten_15 = _clean_quote(payment_days=15, has_written_agreement=False)
    assert evaluate_supplier_quote(unwritten_15, BusinessProfile.UDYAM_MICRO)[0] == []

    # 45 days WITH written agreement -> boundary compliant
    written_45 = _clean_quote(payment_days=45, has_written_agreement=True)
    assert evaluate_supplier_quote(written_45, BusinessProfile.UDYAM_MICRO)[0] == []

    # 46 days WITH written agreement -> exceeds 45-day cap
    written_46 = _clean_quote(payment_days=46, has_written_agreement=True)
    findings_w46, _ = evaluate_supplier_quote(written_46, BusinessProfile.UDYAM_MICRO)
    assert any(f.id == "quote-payment-over-45-days" for f in findings_w46)

    # 30 days with unknown written status -> qualified CA review finding
    unclear_30 = _clean_quote(payment_days=30, has_written_agreement=None)
    findings_unclear, _ = evaluate_supplier_quote(unclear_30, BusinessProfile.UDYAM_MICRO)
    u = next(f for f in findings_unclear if f.id == "quote-payment-written-status-unclear")
    assert u.needs_human_review is True


def test_quote_unknown_role_requires_human_review() -> None:
    quote = _clean_quote(payment_days=60, user_role=CounterpartyRole.UNKNOWN)
    findings, _ = evaluate_supplier_quote(quote, BusinessProfile.UDYAM_MICRO)
    f = next(item for item in findings if item.id == "quote-payment-over-45-review")
    assert f.needs_human_review is True
    assert "role" in f.explanation_en.lower()


def test_quote_pricing_omissions_and_advance_boundaries() -> None:
    # Unspecified GST + missing damaged return window + missing payment days + 60% non-refundable no SLA
    risky = _clean_quote(
        payment_days=None,
        gst_treatment=GstTreatment.UNSPECIFIED,
        damaged_return_window_days=None,
        advance_pct=60,
        is_advance_non_refundable=True,
        delivery_sla_days=None,
    )
    findings, cb = evaluate_supplier_quote(risky, BusinessProfile.UDYAM_MICRO)
    ids = {f.id for f in findings}
    assert {
        "quote-missing-payment-timeline",
        "quote-unspecified-gst",
        "quote-missing-damaged-return-window",
        "quote-high-nonrefundable-advance-no-sla",
    } == ids
    assert cb.true_monthly_cost == 100000  # unspecified GST not silently added

    # Boundary: 50% non-refundable without SLA does NOT trigger >50% trap
    at_50 = _clean_quote(
        advance_pct=50,
        is_advance_non_refundable=True,
        delivery_sla_days=None,
    )
    assert evaluate_supplier_quote(at_50, BusinessProfile.UDYAM_MICRO)[0] == []

    # >50% non-refundable WITH delivery SLA downgrades to negotiate
    with_sla = _clean_quote(
        advance_pct=70,
        is_advance_non_refundable=True,
        delivery_sla_days=10,
    )
    sla_findings, _ = evaluate_supplier_quote(with_sla, BusinessProfile.UDYAM_MICRO)
    adv_f = next(f for f in sla_findings if f.id == "quote-high-nonrefundable-advance")
    assert adv_f.category == FindingCategory.NEGOTIATE


def test_review_regressions_override_keys_contradictory_udyam_and_non_qualifying_omission() -> None:
    # Unknown handwritten override keys fail loudly instead of being silently ignored
    with pytest.raises(ValidationError, match="unknown handwritten override"):
        LeaseExtraction(base_monthly_rent=25000, handwritten_overrides={"base_rent": 28000})

    with pytest.raises(ValidationError, match="unknown handwritten override"):
        SupplierQuoteExtraction(quoted_amount=50000, handwritten_overrides={"amount": 55000})

    # Contradictory supplier Udyam registration (registered=True, tier=UNREGISTERED) -> CA review
    contradictory = _clean_quote(
        payment_days=90,
        supplier_udyam_registered=True,
        supplier_enterprise_tier=EnterpriseTier.UNREGISTERED,
    )
    c_findings, _ = evaluate_supplier_quote(contradictory, BusinessProfile.UDYAM_MICRO)
    c_net = next(f for f in c_findings if f.id == "quote-payment-over-45-review")
    assert c_net.needs_human_review is True
    assert "conflicting" in c_net.explanation_en.lower()

    # Non-qualifying supplier with missing payment days gets no Sec 15 statutory ref
    non_qual_missing_days = _clean_quote(
        payment_days=None,
        supplier_activity_type=EnterpriseActivity.PURE_TRADER,
    )
    nq_findings, _ = evaluate_supplier_quote(non_qual_missing_days, BusinessProfile.UDYAM_MICRO)
    nq_missing = next(f for f in nq_findings if f.id == "quote-missing-payment-timeline")
    assert nq_missing.statutory_ref is None
    assert nq_missing.needs_human_review is False

    # Handwritten price edit on quote preserves pre-override printed base and emits finding
    hw_quote = _clean_quote(
        quoted_amount=100000,
        handwritten_overrides={"quoted_amount": 115000},
    )
    hw_findings, hw_cb = evaluate_supplier_quote(hw_quote, BusinessProfile.UDYAM_MICRO)
    assert hw_cb.printed_monthly_cost == 100000
    assert hw_cb.true_monthly_cost == 115000
    assert (
        hw_cb.printed_monthly_cost + sum(a.amount for a in hw_cb.add_ons)
        == hw_cb.true_monthly_cost
    )
    assert any("handwritten quote override" in a.label for a in hw_cb.add_ons)
    hw_f = next(f for f in hw_findings if f.id == "quote-handwritten-override")
    assert hw_f.category == FindingCategory.NEGOTIATE
    assert hw_f.is_handwritten_override is True
    assert hw_f.needs_human_review is True


def test_wave1_audit_remediations() -> None:
    # 1. Exclusive GST without rate on supplier quote must NOT silently inject 18%
    excl_no_rate = _clean_quote(
        quoted_amount=42000,
        gst_treatment=GstTreatment.EXCLUSIVE,
        gst_rate=None,
    )
    qcf = calculate_quote_cashflow(excl_no_rate)
    assert qcf.gst_amount == 0
    assert qcf.gst_rate is None
    assert qcf.breakdown.true_monthly_cost == 42000
    assert calculate_quote_cost_breakdown(excl_no_rate).true_monthly_cost == 42000
    assert any("exclusive" in u.lower() and "vary" in u.lower() for u in qcf.unknowns)

    excl_findings, excl_cb = evaluate_supplier_quote(excl_no_rate, BusinessProfile.UDYAM_MICRO)
    assert excl_cb.true_monthly_cost == 42000
    gst_rate_f = next(f for f in excl_findings if f.id == "quote-exclusive-gst-rate-missing")
    assert gst_rate_f.category == FindingCategory.MISSING_CLAUSE
    assert gst_rate_f.is_omission is True
    assert gst_rate_f.needs_human_review is True

    # 2. Downward handwritten overrides preserve printed base and track signed delta
    down_lease = LeaseExtraction(
        base_monthly_rent=25000,
        cam_monthly=1000,
        security_deposit=120000,
        gst_treatment=GstTreatment.INCLUSIVE,
        handwritten_overrides={"base_monthly_rent": 22000},
    )
    dl_findings, dl_cf = evaluate_lease(down_lease, BusinessProfile.UDYAM_MICRO)
    assert dl_cf.breakdown.printed_monthly_cost == 25000
    assert dl_cf.effective_base_rent == 22000
    assert dl_cf.handwritten_rent_delta == -3000
    assert all(a.amount >= 0 for a in dl_cf.breakdown.add_ons)
    assert dl_cf.breakdown.true_monthly_cost == 22000 + 1000 + 1200
    assert any("reduces base rent" in u.lower() for u in dl_cf.unknowns)
    dl_hw = next(f for f in dl_findings if f.id == "lease-handwritten-override")
    assert "lowers base rent by ₹3,000" in dl_hw.explanation_en

    down_quote = _clean_quote(
        quoted_amount=50000,
        handwritten_overrides={"quoted_amount": 45000},
    )
    dq_cf = calculate_quote_cashflow(down_quote)
    assert dq_cf.breakdown.printed_monthly_cost == 50000
    assert dq_cf.handwritten_base_delta == -5000
    assert all(a.amount >= 0 for a in dq_cf.breakdown.add_ons)
    assert dq_cf.breakdown.true_monthly_cost == 45000

    # 3. BUYER mirror contradiction: registered=False with MICRO/SMALL -> needs_review
    for tier in (EnterpriseTier.MICRO, EnterpriseTier.SMALL):
        mirror = _clean_quote(
            payment_days=90,
            supplier_udyam_registered=False,
            supplier_enterprise_tier=tier,
        )
        m_findings, _ = evaluate_supplier_quote(mirror, BusinessProfile.UDYAM_MICRO)
        m_net = next(f for f in m_findings if f.id == "quote-payment-over-45-review")
        assert m_net.needs_human_review is True
        assert "conflicting" in m_net.explanation_en.lower()

    # 4. SUPPLIER role requires verified registration and matching tier
    sup_unverified = _clean_quote(
        payment_days=90,
        user_role=CounterpartyRole.SUPPLIER,
        supplier_udyam_registered=None,
        supplier_enterprise_tier=EnterpriseTier.MICRO,
    )
    su_findings, _ = evaluate_supplier_quote(sup_unverified, BusinessProfile.UDYAM_MICRO)
    assert any(
        f.id == "quote-payment-over-45-review" and f.needs_human_review is True
        for f in su_findings
    )

    sup_tier_conflict = _clean_quote(
        payment_days=90,
        user_role=CounterpartyRole.SUPPLIER,
        supplier_udyam_registered=True,
        supplier_enterprise_tier=EnterpriseTier.SMALL,
    )
    sc_findings, _ = evaluate_supplier_quote(sup_tier_conflict, BusinessProfile.UDYAM_MICRO)
    sc_net = next(f for f in sc_findings if f.id == "quote-payment-over-45-review")
    assert sc_net.needs_human_review is True
    assert "conflicts" in sc_net.explanation_en.lower()

    sup_confirmed = _clean_quote(
        payment_days=90,
        user_role=CounterpartyRole.SUPPLIER,
        supplier_udyam_registered=True,
        supplier_enterprise_tier=EnterpriseTier.MICRO,
        supplier_activity_type=EnterpriseActivity.MANUFACTURER,
    )
    s_ok_findings, _ = evaluate_supplier_quote(sup_confirmed, BusinessProfile.UDYAM_MICRO)
    assert any(f.id == "quote-payment-over-45-days" for f in s_ok_findings)

    # 5. >50% advance with unknown refundability and present SLA -> qualified review finding
    unknown_refund = _clean_quote(
        advance_pct=90,
        is_advance_non_refundable=None,
        delivery_sla_days=10,
    )
    ur_findings, _ = evaluate_supplier_quote(unknown_refund, BusinessProfile.UDYAM_MICRO)
    ur_f = next(f for f in ur_findings if f.id == "quote-high-advance-refundability-unclear")
    assert ur_f.category == FindingCategory.NEGOTIATE
    assert ur_f.needs_human_review is True
    assert "non-refundable" not in ur_f.title_en.lower()
    assert "non-refundable" not in ur_f.explanation_en.lower()

    # 6. Evidence key resolution for cam_monthly and freight_or_packing_fee overrides
    cam_lease = _compliant_lease().model_copy(
        update={
            "handwritten_overrides": {"cam_monthly": 4000},
            "evidence": {
                "cam": EvidenceSpan(
                    page_number=2,
                    verbatim_quote="CAM Rs. 4,000/-",
                    bbox=[400, 100, 460, 600],
                    is_handwritten_override=True,
                ),
                "rent": EvidenceSpan(
                    page_number=1,
                    verbatim_quote="Rent Rs. 25,000/-",
                    bbox=[100, 100, 160, 600],
                ),
            },
        }
    )
    cam_findings, _ = evaluate_lease(cam_lease, BusinessProfile.UDYAM_MICRO)
    cam_hw = next(f for f in cam_findings if f.id == "lease-handwritten-override")
    assert cam_hw.page_number == 2
    assert cam_hw.verbatim_quote == "CAM Rs. 4,000/-"

    freight_quote = _clean_quote(
        freight_or_packing_fee=1500,
        handwritten_overrides={"freight_or_packing_fee": 2500},
        evidence={
            "freight": EvidenceSpan(
                page_number=3,
                verbatim_quote="Freight Rs. 2,500/-",
                bbox=[500, 120, 560, 700],
                is_handwritten_override=True,
            ),
            "price": EvidenceSpan(
                page_number=1,
                verbatim_quote="Total Rs. 1,00,000/-",
                bbox=[100, 100, 160, 600],
            ),
        },
    )
    fr_findings, _ = evaluate_supplier_quote(freight_quote, BusinessProfile.UDYAM_MICRO)
    fr_hw = next(f for f in fr_findings if f.id == "quote-handwritten-override")
    assert fr_hw.page_number == 3
    assert fr_hw.verbatim_quote == "Freight Rs. 2,500/-"


def test_canonical_status_badge_policy() -> None:
    def _make_report(findings: list[Finding]) -> ScanReport:
        return ScanReport(
            id="scan-1",
            device_id="dev-1",
            title="Test Scan",
            doc_type=DocType.SHOP_LEASE,
            business_profile=BusinessProfile.UDYAM_MICRO,
            created_at="2026-12-26T16:00:00Z",
            audio_summary_text_en="summary",
            audio_summary_text_kn="ಸಾರಾಂಶ",
            cost_breakdown={"printed_monthly_cost": 10000, "true_monthly_cost": 10000},
            findings=findings,
        )

    def _f(cat: FindingCategory, fid: str) -> Finding:
        return Finding(
            id=fid,
            category=cat,
            is_omission=(cat == FindingCategory.MISSING_CLAUSE),
            title_en="t",
            title_kn="ಕ",
            summary_en="s",
            summary_kn="ಸ",
            explanation_en="e",
            explanation_kn="ವಿ",
            counter_offer_en="c",
            counter_offer_kn="ಪ",
        )

    assert ScanSummary.from_report(_make_report([])).status_badge == StatusBadge.SAFE
    assert (
        ScanSummary.from_report(_make_report([_f(FindingCategory.NEGOTIATE, "n1")])).status_badge
        == StatusBadge.WARNING
    )
    assert (
        ScanSummary.from_report(
            _make_report([_f(FindingCategory.MISSING_CLAUSE, "m1")])
        ).status_badge
        == StatusBadge.WARNING
    )
    assert (
        ScanSummary.from_report(
            _make_report([_f(FindingCategory.WALK_AWAY_TRAP, "w1")])
        ).status_badge
        == StatusBadge.CRITICAL
    )


@pytest.mark.parametrize(
    "profile",
    [
        BusinessProfile.UDYAM_MICRO,
        BusinessProfile.UDYAM_SMALL,
        BusinessProfile.UDYAM_MEDIUM,
        BusinessProfile.TRADER_UNREGISTERED,
    ],
)
def test_ambiguous_default_user_role_requires_human_review(profile: BusinessProfile) -> None:
    # Omitting user_role defaults to UNKNOWN and must NOT assume buyer or supplier issuer.
    quote = SupplierQuoteExtraction(
        quoted_amount=50000.0,
        payment_days=90,
        has_written_agreement=True,
        supplier_udyam_registered=True,
        supplier_enterprise_tier=EnterpriseTier.MICRO,
        supplier_activity_type=EnterpriseActivity.MANUFACTURER,
    )
    assert quote.user_role == CounterpartyRole.UNKNOWN
    findings, _ = evaluate_supplier_quote(quote, profile)
    pmt = next(f for f in findings if f.id == "quote-payment-over-45-review")
    assert pmt.needs_human_review is True
    assert pmt.category == FindingCategory.WALK_AWAY_TRAP


def test_explicit_buyer_role_evaluates_supplier_metadata_independently() -> None:
    # Supplier-issued quote or buyer-issued PO with explicit BUYER role:
    # qualifying micro supplier must still trigger walk-away trap even for medium/unregistered buyer.
    for buyer_profile in (BusinessProfile.UDYAM_MEDIUM, BusinessProfile.TRADER_UNREGISTERED):
        quote = _clean_quote(
            payment_days=90,
            has_written_agreement=True,
            user_role=CounterpartyRole.BUYER,
            supplier_udyam_registered=True,
            supplier_enterprise_tier=EnterpriseTier.MICRO,
            supplier_activity_type=EnterpriseActivity.MANUFACTURER,
        )
        findings, _ = evaluate_supplier_quote(quote, buyer_profile)
        pmt = next(f for f in findings if f.id == "quote-payment-over-45-days")
        assert pmt.category == FindingCategory.WALK_AWAY_TRAP
        assert pmt.needs_human_review is False


def test_explicit_supplier_role_preserves_supplier_eligibility_rules() -> None:
    # Medium or unregistered supplier profile must remain non-qualifying (no MSMED trap).
    for non_qual in (BusinessProfile.UDYAM_MEDIUM, BusinessProfile.TRADER_UNREGISTERED):
        quote = _clean_quote(
            payment_days=90,
            has_written_agreement=True,
            user_role=CounterpartyRole.SUPPLIER,
            supplier_udyam_registered=False,
            supplier_enterprise_tier=EnterpriseTier.UNREGISTERED,
            supplier_activity_type=EnterpriseActivity.MANUFACTURER,
        )
        findings, _ = evaluate_supplier_quote(quote, non_qual)
        assert not any(f.id == "quote-payment-over-45-days" for f in findings)
        assert any(f.id == "quote-payment-long-commercial" for f in findings)

    # Qualifying micro manufacturer with unconfirmed doc registration -> needs_human_review.
    unconfirmed = _clean_quote(
        payment_days=90,
        has_written_agreement=True,
        user_role=CounterpartyRole.SUPPLIER,
        supplier_udyam_registered=None,
        supplier_enterprise_tier=EnterpriseTier.MICRO,
        supplier_activity_type=EnterpriseActivity.MANUFACTURER,
    )
    unconf_findings, _ = evaluate_supplier_quote(unconfirmed, BusinessProfile.UDYAM_MICRO)
    pmt = next(f for f in unconf_findings if f.id == "quote-payment-over-45-review")
    assert pmt.needs_human_review is True


def test_buyer_issued_po_with_explicit_buyer_identity() -> None:
    # Buyer-issued PO addressed to an unverified supplier -> evaluates supplier side only.
    po = _clean_quote(
        quoted_amount=40000.0,
        payment_days=60,
        has_written_agreement=True,
        user_role=CounterpartyRole.BUYER,
        supplier_udyam_registered=None,
        supplier_enterprise_tier=EnterpriseTier.UNKNOWN,
        supplier_activity_type=EnterpriseActivity.UNKNOWN,
    )
    findings, _ = evaluate_supplier_quote(po, BusinessProfile.UDYAM_MICRO)
    pmt = next(f for f in findings if f.id == "quote-payment-over-45-review")
    assert pmt.needs_human_review is True


def test_lease_exclusive_gst_without_rate_emits_assumed_warning() -> None:
    lease_assumed = _compliant_lease().model_copy(
        update={"gst_treatment": GstTreatment.EXCLUSIVE, "gst_rate": None}
    )
    findings_assumed, cashflow = evaluate_lease(lease_assumed, BusinessProfile.UDYAM_MICRO)
    assumed_finding = next(
        f for f in findings_assumed if f.id == "lease-exclusive-gst-rate-assumed"
    )
    assert assumed_finding.category == FindingCategory.MISSING_CLAUSE
    assert assumed_finding.is_omission is True
    assert assumed_finding.needs_human_review is True
    assert cashflow.gst_amount_monthly > 0
    assert "18%" in assumed_finding.explanation_en

    lease_explicit = _compliant_lease().model_copy(
        update={"gst_treatment": GstTreatment.EXCLUSIVE, "gst_rate": 0.18}
    )
    findings_explicit, _ = evaluate_lease(lease_explicit, BusinessProfile.UDYAM_MICRO)
    assert not any(f.id == "lease-exclusive-gst-rate-assumed" for f in findings_explicit)


def test_lease_and_quote_zero_and_large_amounts_do_not_double_count() -> None:
    zero_lease = LeaseExtraction(
        base_monthly_rent=0,
        cam_monthly=0,
        security_deposit=0,
        gst_treatment=GstTreatment.EXEMPT,
    )
    zero_res = calculate_lease_cashflow(zero_lease)
    assert zero_res.breakdown.printed_monthly_cost == 0
    assert zero_res.breakdown.true_monthly_cost == 0
    assert zero_res.breakdown.add_ons == []

    large_quote = SupplierQuoteExtraction(
        quoted_amount=1_00_00_000,  # ₹1 crore
        freight_or_packing_fee=2_50_000,
        gst_treatment=GstTreatment.EXCLUSIVE,
        gst_rate=0.18,
    )
    large_cb = calculate_quote_cost_breakdown(large_quote)
    expected_gst = round((1_00_00_000 + 2_50_000) * 0.18, 2)
    assert large_cb.true_monthly_cost == 1_00_00_000 + 2_50_000 + expected_gst
    assert (
        large_cb.printed_monthly_cost + sum(a.amount for a in large_cb.add_ons)
        == large_cb.true_monthly_cost
    )
    assert format_inr(large_cb.printed_monthly_cost) == "1,00,00,000"


@pytest.mark.parametrize(
    ("payment_days", "has_written", "expected_finding_id"),
    [
        (15, False, None),
        (16, False, "quote-payment-unwritten-over-15-days"),
        (45, True, None),
        (46, True, "quote-payment-over-45-days"),
    ],
)
def test_msmed_payment_day_boundaries_for_qualifying_micro_manufacturer(
    payment_days: int,
    has_written: bool,
    expected_finding_id: str | None,
) -> None:
    quote = _clean_quote(
        payment_days=payment_days,
        has_written_agreement=has_written,
        user_role=CounterpartyRole.BUYER,
        supplier_udyam_registered=True,
        supplier_enterprise_tier=EnterpriseTier.MICRO,
        supplier_activity_type=EnterpriseActivity.MANUFACTURER,
    )
    findings, _ = evaluate_supplier_quote(quote, BusinessProfile.TRADER_UNREGISTERED)
    payment_ids = [f.id for f in findings if f.id.startswith("quote-payment-")]
    if expected_finding_id is None:
        assert payment_ids == []
    else:
        assert payment_ids == [expected_finding_id]
