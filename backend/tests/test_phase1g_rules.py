"""Regression tests for Phase 1G H-2 (omission grounding) and H-3 (localized copy)."""

from __future__ import annotations

import re

import pytest

from app.rules.lease_rules import evaluate_lease
from app.rules.localization import (
    activity_label,
    field_label,
    format_field_list,
    profile_label,
    tier_label,
)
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
from app.schemas import BusinessProfile, Finding

_FORBIDDEN_INTERNAL_TOKENS = re.compile(
    r"\b("
    r"base_monthly_rent|cam_monthly|security_deposit|"
    r"quoted_amount|freight_or_packing_fee|"
    r"udyam_micro|udyam_small|udyam_medium|trader_unregistered|"
    r"pure_trader|service_provider"
    r")\b"
)

_ASCII_WORD_IN_KN_ENUM = re.compile(
    r"supplier profile|counterparty role|registered=|tier=|does not qualify|cannot verify|confirmed Udyam",
    re.IGNORECASE,
)


def _assert_no_leaked_tokens(findings: list[Finding]) -> None:
    for f in findings:
        for field_name in ("title_en", "title_kn", "summary_en", "summary_kn", "explanation_en", "explanation_kn"):
            text = getattr(f, field_name)
            match = _FORBIDDEN_INTERNAL_TOKENS.search(text)
            assert match is None, f"Internal token '{match.group(0)}' leaked in {f.id}.{field_name}: {text}"
        kn_match = _ASCII_WORD_IN_KN_ENUM.search(f.explanation_kn)
        assert kn_match is None, f"Raw English eligibility text '{kn_match.group(0)}' in {f.id}.explanation_kn: {f.explanation_kn}"


def test_lease_omissions_never_attach_unrelated_clause_anchors() -> None:
    # Reproduces Phase 1E defect: CAM ("maintenance") clause present, repair split missing.
    lease = LeaseExtraction(
        base_monthly_rent=25000,
        cam_monthly=3500,
        security_deposit=250000,
        deposit_refund_days=None,
        gst_treatment=GstTreatment.UNSPECIFIED,
        has_bescom_submeter_terms=None,
        has_repair_split_terms=None,
        evidence={
            "rent": EvidenceSpan(page_number=1, verbatim_quote="Rent Rs. 25,000/-", bbox=[300, 70, 350, 850]),
            "deposit": EvidenceSpan(page_number=1, verbatim_quote="Deposit Rs. 2,50,000/-", bbox=[400, 70, 440, 850]),
            "maintenance": EvidenceSpan(page_number=1, verbatim_quote="CAM fixed Rs. 3,500/-", bbox=[492, 73, 541, 843]),
        },
    )
    findings, _ = evaluate_lease(lease, BusinessProfile.UDYAM_MICRO)
    omissions = {f.id: f for f in findings if f.is_omission}
    assert set(omissions.keys()) == {
        "lease-missing-deposit-refund-timeline",
        "lease-missing-bescom-submeter",
        "lease-unspecified-gst",
        "lease-missing-repair-split",
    }
    for oid, finding in omissions.items():
        assert finding.page_number is None, f"{oid} leaked unrelated page_number"
        assert finding.verbatim_quote is None, f"{oid} leaked unrelated verbatim_quote"
        assert finding.bbox is None, f"{oid} leaked unrelated bbox"
    _assert_no_leaked_tokens(findings)


def test_lease_omissions_preserve_genuine_relevant_evidence() -> None:
    lease = LeaseExtraction(
        base_monthly_rent=25000,
        cam_monthly=3500,
        security_deposit=250000,
        deposit_refund_days=None,
        gst_treatment=GstTreatment.EXCLUSIVE,
        gst_rate=None,
        has_bescom_submeter_terms=False,
        has_repair_split_terms=False,
        evidence={
            "deposit_refund": EvidenceSpan(page_number=2, verbatim_quote="Refund: TBD", bbox=[120, 80, 160, 700]),
            "gst": EvidenceSpan(page_number=2, verbatim_quote="GST extra as applicable", bbox=[220, 80, 260, 700]),
            "electricity": EvidenceSpan(page_number=2, verbatim_quote="Power billed as decided", bbox=[320, 80, 360, 700]),
            "repairs": EvidenceSpan(page_number=2, verbatim_quote="Repairs per owner", bbox=[420, 80, 460, 700]),
        },
    )
    findings, _ = evaluate_lease(lease, BusinessProfile.UDYAM_MICRO)
    by_id = {f.id: f for f in findings}
    assert by_id["lease-missing-deposit-refund-timeline"].verbatim_quote == "Refund: TBD"
    assert by_id["lease-exclusive-gst-rate-assumed"].verbatim_quote == "GST extra as applicable"
    assert by_id["lease-missing-bescom-submeter"].verbatim_quote == "Power billed as decided"
    assert by_id["lease-missing-repair-split"].verbatim_quote == "Repairs per owner"
    _assert_no_leaked_tokens(findings)


def test_quote_omissions_never_attach_unrelated_clause_anchors() -> None:
    quote = SupplierQuoteExtraction(
        quoted_amount=50000,
        payment_days=None,
        gst_treatment=GstTreatment.UNSPECIFIED,
        damaged_return_window_days=None,
        advance_pct=60,
        delivery_sla_days=None,
        is_advance_non_refundable=None,
        user_role=CounterpartyRole.BUYER,
        evidence={
            "price": EvidenceSpan(page_number=1, verbatim_quote="Total Rs. 50,000/-", bbox=[200, 60, 250, 800]),
            "payment_terms": EvidenceSpan(page_number=1, verbatim_quote="Cheque payment accepted", bbox=[350, 60, 400, 800]),
            "warranty": EvidenceSpan(page_number=1, verbatim_quote="12-month manufacturer warranty", bbox=[500, 60, 550, 800]),
        },
    )
    findings, _ = evaluate_supplier_quote(quote, BusinessProfile.UDYAM_MICRO)
    by_id = {f.id: f for f in findings}
    for oid in (
        "quote-missing-payment-timeline",
        "quote-unspecified-gst",
        "quote-missing-damaged-return-window",
        "quote-high-advance-missing-sla",
    ):
        assert oid in by_id
        assert by_id[oid].page_number is None, f"{oid} leaked unrelated page_number"
        assert by_id[oid].verbatim_quote is None, f"{oid} leaked unrelated verbatim_quote"
        assert by_id[oid].bbox is None, f"{oid} leaked unrelated bbox"
    _assert_no_leaked_tokens(findings)


def test_quote_omissions_preserve_genuine_relevant_evidence() -> None:
    quote = SupplierQuoteExtraction(
        quoted_amount=50000,
        payment_days=30,
        gst_treatment=GstTreatment.EXCLUSIVE,
        gst_rate=None,
        damaged_return_window_days=None,
        advance_pct=60,
        delivery_sla_days=None,
        is_advance_non_refundable=None,
        user_role=CounterpartyRole.BUYER,
        evidence={
            "gst": EvidenceSpan(page_number=1, verbatim_quote="GST extra", bbox=[200, 60, 240, 700]),
            "returns": EvidenceSpan(page_number=1, verbatim_quote="Returns: subject to approval", bbox=[400, 60, 440, 700]),
            "advance": EvidenceSpan(page_number=1, verbatim_quote="60% advance with order", bbox=[600, 60, 640, 700]),
        },
    )
    findings, _ = evaluate_supplier_quote(quote, BusinessProfile.UDYAM_MICRO)
    by_id = {f.id: f for f in findings}
    assert by_id["quote-exclusive-gst-rate-missing"].verbatim_quote == "GST extra"
    assert by_id["quote-missing-damaged-return-window"].verbatim_quote == "Returns: subject to approval"
    assert by_id["quote-high-advance-missing-sla"].verbatim_quote == "60% advance with order"
    _assert_no_leaked_tokens(findings)


def test_override_evidence_does_not_fall_back_to_unrelated_field() -> None:
    lease = LeaseExtraction(
        base_monthly_rent=25000,
        cam_monthly=3500,
        security_deposit=250000,
        handwritten_overrides={"cam_monthly": 4000},
        evidence={
            "rent": EvidenceSpan(page_number=1, verbatim_quote="Rent Rs. 25,000/-", bbox=[100, 100, 150, 700]),
            "deposit": EvidenceSpan(page_number=1, verbatim_quote="Deposit Rs. 2,50,000/-", bbox=[200, 100, 250, 700]),
        },
    )
    findings, _ = evaluate_lease(lease, BusinessProfile.UDYAM_MICRO)
    hw = next(f for f in findings if f.id == "lease-handwritten-override")
    assert hw.page_number is None and hw.verbatim_quote is None and hw.bbox is None
    assert "monthly maintenance (CAM) charge" in hw.summary_en
    assert "ಮಾಸಿಕ ನಿರ್ವಹಣಾ (CAM) ಶುಲ್ಕ" in hw.summary_kn
    _assert_no_leaked_tokens(findings)


def test_localization_helpers_cover_all_required_fields_and_enums() -> None:
    for key in ("base_monthly_rent", "cam_monthly", "security_deposit", "quoted_amount", "freight_or_packing_fee"):
        assert "_" not in field_label(key, "en")
        assert "_" not in field_label(key, "kn")
    assert format_field_list(["base_monthly_rent", "cam_monthly"], "en") == (
        "monthly base rent and monthly maintenance (CAM) charge"
    )
    assert format_field_list(["base_monthly_rent", "cam_monthly"], "kn") == (
        "ಮಾಸಿಕ ಮೂಲ ಬಾಡಿಗೆ ಮತ್ತು ಮಾಸಿಕ ನಿರ್ವಹಣಾ (CAM) ಶುಲ್ಕ"
    )
    for prof in ("udyam_micro", "udyam_small", "udyam_medium", "trader_unregistered"):
        assert "_" not in profile_label(prof, "en")
        assert "_" not in profile_label(prof, "kn")
    for t in ("micro", "small", "medium", "unregistered", "unknown"):
        assert "_" not in tier_label(t, "en")
        assert "_" not in tier_label(t, "kn")
    for act in ("manufacturer", "service_provider", "pure_trader", "unknown"):
        assert "_" not in activity_label(act, "en")
        assert "_" not in activity_label(act, "kn")


@pytest.mark.parametrize(
    ("role", "profile", "reg", "tier", "activity"),
    [
        (CounterpartyRole.UNKNOWN, BusinessProfile.UDYAM_MICRO, None, EnterpriseTier.UNKNOWN, EnterpriseActivity.UNKNOWN),
        (CounterpartyRole.BUYER, BusinessProfile.UDYAM_MICRO, True, EnterpriseTier.MICRO, EnterpriseActivity.MANUFACTURER),
        (CounterpartyRole.BUYER, BusinessProfile.UDYAM_MICRO, True, EnterpriseTier.SMALL, EnterpriseActivity.SERVICE_PROVIDER),
        (CounterpartyRole.BUYER, BusinessProfile.UDYAM_MICRO, True, EnterpriseTier.MEDIUM, EnterpriseActivity.MANUFACTURER),
        (CounterpartyRole.BUYER, BusinessProfile.UDYAM_MICRO, False, EnterpriseTier.UNREGISTERED, EnterpriseActivity.PURE_TRADER),
        (CounterpartyRole.BUYER, BusinessProfile.UDYAM_MICRO, False, EnterpriseTier.MICRO, EnterpriseActivity.MANUFACTURER),
        (CounterpartyRole.BUYER, BusinessProfile.UDYAM_MICRO, True, EnterpriseTier.UNREGISTERED, EnterpriseActivity.UNKNOWN),
        (CounterpartyRole.SUPPLIER, BusinessProfile.UDYAM_MEDIUM, True, EnterpriseTier.MEDIUM, EnterpriseActivity.MANUFACTURER),
        (CounterpartyRole.SUPPLIER, BusinessProfile.TRADER_UNREGISTERED, False, EnterpriseTier.UNREGISTERED, EnterpriseActivity.PURE_TRADER),
        (CounterpartyRole.SUPPLIER, BusinessProfile.UDYAM_MICRO, True, EnterpriseTier.SMALL, EnterpriseActivity.MANUFACTURER),
        (CounterpartyRole.SUPPLIER, BusinessProfile.UDYAM_MICRO, True, EnterpriseTier.MICRO, EnterpriseActivity.MANUFACTURER),
        (CounterpartyRole.SUPPLIER, BusinessProfile.UDYAM_SMALL, True, EnterpriseTier.SMALL, EnterpriseActivity.UNKNOWN),
    ],
)
def test_quote_matrix_emits_zero_internal_tokens_or_english_reasons_in_kannada(
    role: CounterpartyRole,
    profile: BusinessProfile,
    reg: bool | None,
    tier: EnterpriseTier,
    activity: EnterpriseActivity,
) -> None:
    quote = SupplierQuoteExtraction(
        quoted_amount=80000,
        freight_or_packing_fee=2500,
        payment_days=60,
        has_written_agreement=True,
        payment_trigger=PaymentTrigger.INVOICE_DATE,
        user_role=role,
        supplier_udyam_registered=reg,
        supplier_enterprise_tier=tier,
        supplier_activity_type=activity,
        handwritten_overrides={"quoted_amount": 85000, "freight_or_packing_fee": 3000},
    )
    findings, _ = evaluate_supplier_quote(quote, profile)
    assert findings
    _assert_no_leaked_tokens(findings)
